"""Lógica de datos del catálogo, separada de la interfaz de Streamlit para poder testearla."""
import base64
import mimetypes
import os
import zipfile

import pandas as pd

# Filas (base 0) donde están los encabezados en los Excel que exporta el sistema de gestión.
FILA_ENCABEZADO_STOCK = 2
FILA_ENCABEZADO_PRECIO = 6

IMAGEN_SIN_FOTO = "https://via.placeholder.com/400?text=Sin+Foto"

EXTENSIONES_IMAGEN = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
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


def imagenes_de_zip(archivo_zip, max_bytes=MAX_BYTES_ZIP, max_archivos=MAX_ARCHIVOS_ZIP):
    """Lee las imágenes del ZIP en memoria y devuelve {sku en minúsculas: data URI}.

    El SKU es el nombre del archivo sin extensión; se ignoran carpetas, archivos que no son imagen
    y la basura de macOS (__MACOSX/._foto.png). Si dos archivos tienen el mismo SKU, gana el primero.
    Lanza ValueError si el ZIP descomprimido supera los límites, y zipfile.BadZipFile si no es un ZIP.
    """
    with zipfile.ZipFile(archivo_zip) as z:
        imagenes = []
        for info in z.infolist():
            nombre = os.path.basename(info.filename)
            if info.is_dir() or not nombre or nombre.startswith('.'):
                continue
            if os.path.splitext(nombre)[1].lower() in EXTENSIONES_IMAGEN:
                imagenes.append((info, nombre))
        if len(imagenes) > max_archivos:
            raise ValueError(f"El ZIP tiene {len(imagenes)} imágenes; el máximo es {max_archivos}.")
        total = sum(info.file_size for info, _ in imagenes)
        if total > max_bytes:
            raise ValueError(f"El ZIP descomprimido pesa {total // (1024 * 1024)} MB; el máximo es {max_bytes // (1024 * 1024)} MB.")

        indice = {}
        for info, nombre in imagenes:
            sku = os.path.splitext(nombre)[0].strip().lower()
            if sku not in indice:
                mime = mimetypes.guess_type(nombre)[0] or "image/png"
                indice[sku] = f"data:{mime};base64,{base64.b64encode(z.read(info)).decode('ascii')}"
    return indice


def imagen_de_producto(sku, imagenes):
    """Devuelve la data URI de la foto del SKU, o el placeholder si no hay."""
    return imagenes.get(str(sku).strip().lower(), IMAGEN_SIN_FOTO)
