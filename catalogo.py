"""Lógica de datos del catálogo, separada de la interfaz de Streamlit para poder testearla."""
import base64
import io
import os
import re
import unicodedata
import zipfile
from urllib.parse import quote

import pandas as pd
from PIL import Image

# Filas (base 0) donde están los encabezados en los Excel que exporta el sistema de gestión.
FILA_ENCABEZADO_STOCK = 2
FILA_ENCABEZADO_PRECIO = 6

# Imagen genérica para productos sin foto: SVG incluido en la app (antes era via.placeholder.com,
# un servicio que ya no existe; el PDF intentaba bajarla por cada producto sin foto).
_SVG_SIN_FOTO = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120">'
    '<rect width="120" height="120" fill="#EFEAE3"/>'
    '<g fill="none" stroke="#B5AA9C" stroke-width="4" stroke-linejoin="round">'
    '<rect x="30" y="38" width="60" height="44" rx="6"/>'
    '<circle cx="60" cy="60" r="11"/><path d="M48 38l5-8h14l5 8"/></g>'
    '<text x="60" y="102" font-family="sans-serif" font-size="11" fill="#8C8278" text-anchor="middle">Sin foto</text>'
    '</svg>'
)
IMAGEN_SIN_FOTO = "data:image/svg+xml;charset=utf-8," + quote(_SVG_SIN_FOTO)

EXTENSIONES_IMAGEN = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
LADO_MINIATURA_PX = 480
# Límites del ZIP de fotos (descomprimido) para no agotar la memoria del servidor.
MAX_BYTES_ZIP = 300 * 1024 * 1024
MAX_ARCHIVOS_ZIP = 5000


def leer_excels(archivo_stock, archivo_precio):
    """Lee los Excel de stock y de precios tal como salen del sistema (códigos como texto)."""
    df_stock = pd.read_excel(archivo_stock, header=FILA_ENCABEZADO_STOCK, dtype={'Código Producto': str})
    df_precio = pd.read_excel(archivo_precio, header=FILA_ENCABEZADO_PRECIO, dtype={'Código': str})
    return df_stock, df_precio


def normalizar_sku(serie):
    """Pasa los códigos a texto comparable entre los dos Excel; vacíos quedan como <NA>.

    Si un código llega como float (1001.0, columna numérica con celdas vacías), se le quita el ".0".
    """
    s = serie.astype("string").str.strip()
    s = s.str.replace(r"^(\d+)\.0+$", r"\1", regex=True)
    return s.mask(s == "")


def armar_catalogo(df_stock, df_precio):
    """Cruza stock y precios por código y deja solo productos con stock, ordenados por rubro y nombre.

    Devuelve un DataFrame con al menos las columnas SKU, Nombre, Precio, Stock y Rubro.
    Los productos sin código se descartan (dos vacíos no deben emparejarse entre sí).
    """
    df_stock = df_stock.assign(
        SKU=normalizar_sku(df_stock['Código Producto']),
        Rubro=df_stock['Rubro'].fillna('Otras Categorías').astype(str).str.title(),
        **{'Stock Disponible': pd.to_numeric(df_stock['Stock Disponible'], errors='coerce').fillna(0)},
    ).dropna(subset=['SKU'])
    df_precio = df_precio.assign(SKU=normalizar_sku(df_precio['Código'])).dropna(subset=['SKU'])
    df_stock_pos = df_stock[df_stock['Stock Disponible'] > 0]

    df_catalogo = pd.merge(df_precio, df_stock_pos[['SKU', 'Stock Disponible', 'Rubro']], on='SKU', how='inner')
    df_catalogo = df_catalogo.rename(
        columns={'Producto': 'Nombre', 'Precio De Venta Con IVA($)': 'Precio', 'Stock Disponible': 'Stock'}
    )
    return df_catalogo.sort_values(by=['Rubro', 'Nombre'])


def format_precio(valor):
    """Formatea un precio al estilo argentino: $1.234,50."""
    try:
        return f"${valor:,.2f}".replace(',', 'X').replace('.', ',').replace('X', '.')
    except Exception:
        return f"${valor}"


A4_MM = (210, 297)
MARGEN_MM = 10
ENCABEZADO_MM = 14 + 5  # alto del encabezado + espacio debajo
GAP_FILAS_MM = 5
GAP_COLUMNAS_MM = 4
CAJA_MINIMA_MM = 12


def medidas_hoja(horizontal, columnas, filas, mostrar_sku=True, mostrar_stock=True, mostrar_precio=True):
    """Medidas (en mm) de la hoja y de la foto de cada tarjeta para que `filas` x `columnas` entren justas.

    Las usa el CSS de la vista previa y del PDF, así los dos se ven igual.
    """
    ancho, alto = (A4_MM[1], A4_MM[0]) if horizontal else A4_MM
    alto_util = alto - 2 * MARGEN_MM - ENCABEZADO_MM
    alto_fila = (alto_util - GAP_FILAS_MM * (filas - 1)) / filas
    # Texto bajo la foto: margen + nombre (2 líneas) + código + stock + precio + holgura para bordes y padding.
    alto_texto = 2 + 8.5 + 3 * mostrar_sku + 4 * mostrar_stock + 7 * mostrar_precio + 5
    caja = max(CAJA_MINIMA_MM, alto_fila - alto_texto)
    ancho_columna = (ancho - 2 * MARGEN_MM - GAP_COLUMNAS_MM * (columnas - 1)) / columnas
    circulo = 0.86 * min(caja, ancho_columna - 4)
    return {
        'ancho': ancho,
        'alto': alto,
        'caja_alto': round(caja, 1),
        'circulo': round(circulo, 1),
        'gap_filas': GAP_FILAS_MM,
        'gap_columnas': GAP_COLUMNAS_MM,
        'alto_fila': round(alto_fila, 1),
        'alto_texto': alto_texto,
        'portada_img_alto': round(alto * 0.42, 1),
    }


def filas_maximas(horizontal, mostrar_sku=True, mostrar_stock=True, mostrar_precio=True, tope=4):
    """Cuántas filas entran en la hoja sin que la foto quede más chica que CAJA_MINIMA_MM."""
    for filas in range(tope, 1, -1):
        m = medidas_hoja(horizontal, 1, filas, mostrar_sku, mostrar_stock, mostrar_precio)
        if m['alto_fila'] - m['alto_texto'] >= CAJA_MINIMA_MM:
            return filas
    return 1


def oscurecer(color_hex, factor=0.7):
    """Versión más oscura de un color (#RRGGBB), para usar el color de marca como texto legible."""
    h = color_hex.lstrip('#')
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return '#{:02X}{:02X}{:02X}'.format(*(round(c * factor) for c in (r, g, b)))


# --- FOTOS ---
# Las fotos del ZIP pueden llamarse por código ("00133.webp", "133.webp") o por nombre del producto,
# como las exporta la tienda online ("globo-metalizado-16-signo-interrogacion-0.webp").


def slug(texto):
    """'GLOBO METALIZADO 18" PRIMER AÑITO' -> 'globo-metalizado-18-primer-anito'."""
    t = unicodedata.normalize('NFKD', str(texto)).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', '-', t).strip('-')


def _sin_ceros(codigo):
    return codigo.lstrip('0') or '0'


def _slug_de_foto(nombre_sin_ext):
    """Quita los sufijos que agrega la tienda: número de foto ("-0") e id aleatorio ("-1xijp")."""
    s = re.sub(r'-\d+$', '', nombre_sin_ext)
    return re.sub(r'-[a-z0-9]{5}$', '', s) if re.search(r'\d', s[-5:]) else s


def indice_zip(archivo_zip, max_bytes=MAX_BYTES_ZIP, max_archivos=MAX_ARCHIVOS_ZIP):
    """Arma el índice de fotos del ZIP sin descomprimirlas: {'codigos': {...}, 'nombres': {...}}.

    'codigos' va de código sin ceros a la izquierda -> archivo; 'nombres' de slug -> archivo.
    Se ignoran carpetas, archivos que no son imagen y la basura de macOS (__MACOSX/._foto.png).
    Si dos archivos dan la misma clave, gana el primero.
    Lanza ValueError si el ZIP descomprimido supera los límites, y zipfile.BadZipFile si no es un ZIP.
    """
    with zipfile.ZipFile(archivo_zip) as z:
        imagenes = []
        for info in z.infolist():
            nombre = os.path.basename(info.filename)
            if info.is_dir() or not nombre or nombre.startswith('.'):
                continue
            if os.path.splitext(nombre)[1].lower() in EXTENSIONES_IMAGEN:
                imagenes.append(info)
    if len(imagenes) > max_archivos:
        raise ValueError(f"El ZIP tiene {len(imagenes)} imágenes; el máximo es {max_archivos}.")
    total = sum(info.file_size for info in imagenes)
    if total > max_bytes:
        raise ValueError(f"El ZIP descomprimido pesa {total // (1024 * 1024)} MB; el máximo es {max_bytes // (1024 * 1024)} MB.")

    exactos, codigos, nombres = {}, {}, {}
    for info in imagenes:
        base = os.path.splitext(os.path.basename(info.filename))[0].strip().lower()
        exactos.setdefault(base, info.filename)
        if base.isdigit():
            codigos.setdefault(_sin_ceros(base), info.filename)
        else:
            nombres.setdefault(_slug_de_foto(slug(base)), info.filename)
    return {'exactos': exactos, 'codigos': codigos, 'nombres': nombres}


def buscar_foto(sku, nombre, indice):
    """Archivo del ZIP que corresponde al producto, o None. Prueba, en orden:

    1. el código exacto ("00133" -> "00133.webp");
    2. el nombre del producto igual al nombre de la foto ("PULSERA QUIMICA X50" -> "pulsera-quimica-x50-0.webp");
    3. el código ignorando ceros a la izquierda ("00113" -> "113.webp"). Va después del nombre porque en las
       fotos a veces es otro producto ("373.webp" son globos, el 00373 es un delantal con foto por nombre);
    4. un nombre de foto que empieza como el del producto (o al revés), solo si hay una única coincidencia
       y el nombre tiene al menos 3 palabras, para no pegar fotos de otro producto.
    """
    codigo = str(sku).strip().lower()
    s = slug(nombre)
    encontrado = (
        indice['exactos'].get(codigo)
        or (indice['nombres'].get(s) if s else None)
        or (indice['codigos'].get(_sin_ceros(codigo)) if codigo.isdigit() else None)
    )
    if encontrado or not s:
        return encontrado
    if s.count('-') >= 2:
        candidatos = [f for k, f in indice['nombres'].items() if k.startswith(s + '-') or s.startswith(k + '-')]
        if len(candidatos) == 1:
            return candidatos[0]
    return None


def miniatura(datos, lado_max=LADO_MINIATURA_PX):
    """Achica la foto (lado mayor <= lado_max) y la devuelve como data URI JPEG; None si no se puede leer.

    A ~60 mm de ancho en el PDF, 480 px dan ~200 dpi: alcanza para imprimir.
    JPEG y no WebP/PNG: WeasyPrint mete los JPEG tal cual en el PDF, y los demás formatos los guarda
    decodificados. Con el catálogo real el PDF pasó de 72 MB a ~14 MB y se genera mucho más rápido.
    La transparencia (pocas fotos la tienen) queda sobre blanco, el fondo del círculo de la tarjeta.
    """
    try:
        with Image.open(io.BytesIO(datos)) as img:
            img.draft('RGB', (lado_max, lado_max))  # en JPEG decodifica ya achicado (más rápido)
            img.thumbnail((lado_max, lado_max), reducing_gap=2.0)
            rgba = img.convert('RGBA')
            fondo = Image.new('RGB', rgba.size, (255, 255, 255))
            fondo.paste(rgba, mask=rgba.getchannel('A'))
            salida = io.BytesIO()
            fondo.save(salida, format='JPEG', quality=82, optimize=True)
    except Exception:
        return None
    return f"data:image/jpeg;base64,{base64.b64encode(salida.getvalue()).decode('ascii')}"


def fotos_del_catalogo(archivo_zip, df_catalogo, indice):
    """Devuelve ({sku: data URI de la miniatura}, [skus sin foto]) para los productos del catálogo.

    Solo se descomprimen y achican las fotos de productos del catálogo, no todo el ZIP.
    """
    fotos, sin_foto, cache = {}, [], {}
    with zipfile.ZipFile(archivo_zip) as z:
        for sku, nombre in zip(df_catalogo['SKU'], df_catalogo['Nombre'], strict=True):
            archivo = buscar_foto(sku, nombre, indice)
            if archivo and archivo not in cache:
                cache[archivo] = miniatura(z.read(archivo))
            uri = cache.get(archivo) if archivo else None
            if uri:
                fotos[str(sku)] = uri
            else:
                sin_foto.append(str(sku))
    return fotos, sin_foto


def imagen_de_producto(sku, fotos):
    """Devuelve la foto del producto o la imagen genérica (incluida en la app, sin internet)."""
    return fotos.get(str(sku), IMAGEN_SIN_FOTO)
