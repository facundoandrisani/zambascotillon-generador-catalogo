"""Lógica de datos del catálogo, separada de la interfaz de Streamlit para poder testearla."""
import base64
import os
import shutil
import zipfile

import pandas as pd

# Filas (base 0) donde están los encabezados en los Excel que exporta el sistema de gestión.
FILA_ENCABEZADO_STOCK = 2
FILA_ENCABEZADO_PRECIO = 6

IMAGEN_SIN_FOTO = "https://via.placeholder.com/400?text=Sin+Foto"

EXTENSIONES_IMAGEN = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
# Límites del ZIP de fotos (descomprimido) para no llenar el disco del servidor.
MAX_BYTES_ZIP = 300 * 1024 * 1024
MAX_ARCHIVOS_ZIP = 5000


def leer_excels(archivo_stock, archivo_precio):
    """Lee los Excel de stock y de precios tal como salen del sistema."""
    df_stock = pd.read_excel(archivo_stock, header=FILA_ENCABEZADO_STOCK)
    df_precio = pd.read_excel(archivo_precio, header=FILA_ENCABEZADO_PRECIO)
    return df_stock, df_precio


def normalizar_sku(serie):
    """Pasa los códigos a texto comparable entre los dos Excel.

    Si la columna tiene celdas vacías, pandas la lee como float y 1001 queda "1001.0";
    se quita ese ".0" para que cruce con "1001". Las celdas vacías quedan como <NA>.
    """
    s = serie.astype("string").str.strip()
    return s.str.replace(r"^(\d+)\.0+$", r"\1", regex=True)


def armar_catalogo(df_stock, df_precio):
    """Cruza stock y precios por código y deja solo productos con stock, ordenados por rubro y nombre.

    Devuelve un DataFrame con al menos las columnas SKU, Nombre, Precio, Stock y Rubro.
    """
    df_stock = df_stock.copy()
    df_precio = df_precio.copy()

    df_stock['SKU'] = normalizar_sku(df_stock['Código Producto'])
    df_precio['SKU'] = normalizar_sku(df_precio['Código'])
    # Sin código no hay cruce posible (y dos vacíos no deben emparejarse entre sí).
    df_stock = df_stock[df_stock['SKU'].fillna('') != '']
    df_precio = df_precio[df_precio['SKU'].fillna('') != '']

    df_stock['Rubro'] = df_stock['Rubro'].fillna('Otras Categorías').astype(str).str.title()
    df_stock['Stock Disponible'] = pd.to_numeric(df_stock['Stock Disponible'], errors='coerce').fillna(0)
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


def extraer_zip_imagenes(archivo_zip, destino, max_bytes=MAX_BYTES_ZIP, max_archivos=MAX_ARCHIVOS_ZIP):
    """Vacía `destino` y extrae ahí (sin subcarpetas) solo las imágenes del ZIP.

    Lanza ValueError si el ZIP descomprimido supera los límites, y zipfile.BadZipFile si no es un ZIP.
    Devuelve la cantidad de imágenes extraídas.
    """
    shutil.rmtree(destino, ignore_errors=True)
    os.makedirs(destino, exist_ok=True)
    with zipfile.ZipFile(archivo_zip) as z:
        imagenes = []
        for info in z.infolist():
            nombre = os.path.basename(info.filename)
            if info.is_dir() or not nombre or nombre.startswith('.'):
                continue  # carpetas y basura de macOS (__MACOSX/._foto.png)
            if os.path.splitext(nombre)[1].lower() in EXTENSIONES_IMAGEN:
                imagenes.append((info, nombre))
        if len(imagenes) > max_archivos:
            raise ValueError(f"El ZIP tiene {len(imagenes)} imágenes; el máximo es {max_archivos}.")
        total = sum(info.file_size for info, _ in imagenes)
        if total > max_bytes:
            raise ValueError(f"El ZIP descomprimido pesa {total // (1024 * 1024)} MB; el máximo es {max_bytes // (1024 * 1024)} MB.")
        for info, nombre in imagenes:
            # basename: ignora rutas del ZIP, así nada se escribe fuera de `destino`.
            with z.open(info) as origen, open(os.path.join(destino, nombre), 'wb') as dst:
                shutil.copyfileobj(origen, dst)
    return len(imagenes)


def obtener_imagen_base64(sku, carpeta_base):
    """Busca en carpeta_base (recursivo) una imagen cuyo nombre sin extensión sea el SKU y la devuelve como data URI."""
    if os.path.exists(carpeta_base):
        for root, _, archivos in os.walk(carpeta_base):
            for archivo in archivos:
                nombre_sin_ext = str(os.path.splitext(archivo)[0]).strip().lower()
                if nombre_sin_ext == str(sku).strip().lower():
                    abs_path = os.path.join(root, archivo)
                    try:
                        with open(abs_path, "rb") as f:
                            data = f.read()
                            ext = os.path.splitext(archivo)[1].lower().replace(".", "")
                            mime = "jpeg" if ext in ["jpg", "jpeg"] else ext
                            return f"data:image/{mime};base64,{base64.b64encode(data).decode('utf-8')}"
                    except Exception:
                        pass
    return IMAGEN_SIN_FOTO
