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
