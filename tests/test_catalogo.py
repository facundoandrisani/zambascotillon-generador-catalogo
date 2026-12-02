import base64
import io
import zipfile

import pandas as pd
import pytest
from PIL import Image

from catalogo import (
    IMAGEN_SIN_FOTO,
    armar_catalogo,
    buscar_foto,
    filas_maximas,
    format_precio,
    fotos_del_catalogo,
    imagen_de_producto,
    indice_zip,
    leer_excels,
    medidas_hoja,
    miniatura,
    normalizar_sku,
    oscurecer,
)

ENCABEZADO_STOCK = ['Código Producto', 'Rubro', 'Stock Disponible']
ENCABEZADO_PRECIO = ['Código', 'Producto', 'Precio De Venta Con IVA($)']


def _stock(filas):
    return pd.DataFrame(filas, columns=ENCABEZADO_STOCK)


def _precios(filas):
    return pd.DataFrame(filas, columns=ENCABEZADO_PRECIO)


def _excel(filas_basura, encabezado, datos):
    """Excel en memoria con el formato del sistema: filas de basura arriba del encabezado."""
    buf = io.BytesIO()
    filas = [['basura']] * filas_basura + [encabezado] + datos
    pd.DataFrame(filas).to_excel(buf, header=False, index=False)
    buf.seek(0)
    return buf


def _zip(archivos):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        for nombre, data in archivos.items():
            z.writestr(nombre, data)
    buf.seek(0)
    return buf


# --- armar_catalogo / normalizar_sku ---

def test_armar_catalogo_cruza_por_codigo_y_descarta_sin_stock():
    stock = _stock([
        (' A1 ', 'globos', 5),
        ('B2', 'velas', 0),
        ('C3', None, 'no-numero'),
        ('D4', 'velas', 20),
    ])
    precios = _precios([
        ('A1', 'Globo rojo', 100.0),
        ('B2', 'Vela 1', 50.0),
        ('C3', 'Sin dato', 10.0),
        ('D4', 'Vela 2', 70.0),
        ('Z9', 'Sin stock cargado', 1.0),
    ])

    cat = armar_catalogo(stock, precios)

    assert list(cat['SKU']) == ['A1', 'D4']
    assert list(cat['Rubro']) == ['Globos', 'Velas']
    assert list(cat['Nombre']) == ['Globo rojo', 'Vela 2']
    assert list(cat['Precio']) == [100.0, 70.0]
    assert list(cat['Stock']) == [5, 20]


def test_armar_catalogo_rubro_vacio_va_a_otras_categorias():
    cat = armar_catalogo(_stock([('X', None, 3)]), _precios([('X', 'Algo', 1.0)]))
    assert cat.iloc[0]['Rubro'] == 'Otras Categorías'


def test_armar_catalogo_no_modifica_los_dataframes_de_entrada():
    stock = _stock([('A', 'r', 1)])
    precios = _precios([('A', 'p', 1.0)])
    armar_catalogo(stock, precios)
    assert 'SKU' not in stock.columns
    assert 'SKU' not in precios.columns


def test_normalizar_sku_quita_punto_cero_y_vacios_quedan_na():
    serie = pd.Series([1001.0, None, ' AB-1 ', '0012', 7, '  '])
    assert list(normalizar_sku(serie).fillna('<NA>')) == ['1001', '<NA>', 'AB-1', '0012', '7', '<NA>']


def test_armar_catalogo_codigos_numericos_con_celda_vacia_igual_cruzan():
    # Regresión: una celda vacía hacía que pandas leyera 1001 como 1001.0 y el producto no cruzaba.
    stock = _stock([(1001, 'globos', 5), (None, 'globos', 3)])
    precios = _precios([(1001, 'Globo', 10.0)])
    cat = armar_catalogo(stock, precios)
    assert list(cat['SKU']) == ['1001']


def test_armar_catalogo_codigos_vacios_no_se_emparejan_entre_si():
    stock = _stock([(None, 'globos', 5)])
    precios = _precios([(None, 'Sin código', 10.0)])
    assert armar_catalogo(stock, precios).empty


# --- leer_excels ---

def test_leer_excels_respeta_filas_de_encabezado():
    stock = _excel(2, ENCABEZADO_STOCK, [['A1', 'globos', 4]])
    precios = _excel(6, ENCABEZADO_PRECIO, [['A1', 'Globo', 10]])

    cat = armar_catalogo(*leer_excels(stock, precios))

    assert list(cat['SKU']) == ['A1']


def test_leer_excels_codigos_numericos_con_celda_vacia_cruzan():
    # Regresión desde el Excel real: la celda vacía no debe convertir los códigos en "1001.0".
    stock = _excel(2, ENCABEZADO_STOCK, [[1001, 'globos', 4], [None, 'globos', 1]])
    precios = _excel(6, ENCABEZADO_PRECIO, [[1001, 'Globo', 10]])

    cat = armar_catalogo(*leer_excels(stock, precios))

    assert list(cat['SKU']) == ['1001']


def test_leer_excels_acepta_precios_en_xls(tmp_path):
    xlwt = pytest.importorskip('xlwt')
    libro = xlwt.Workbook()
    hoja = libro.add_sheet('Precios')
    for fila, valores in ((6, ENCABEZADO_PRECIO), (7, [1001, 'Globo', 99.5])):
        for col, valor in enumerate(valores):
            hoja.write(fila, col, valor)
    ruta_xls = tmp_path / 'precios.xls'
    libro.save(str(ruta_xls))

    stock = _excel(2, ENCABEZADO_STOCK, [[1001, 'globos', 2]])
    cat = armar_catalogo(*leer_excels(stock, ruta_xls))

    assert list(cat['SKU']) == ['1001']
    assert list(cat['Precio']) == [99.5]


# --- format_precio ---

def test_format_precio_estilo_argentino():
    assert format_precio(1234.5) == '$1.234,50'
    assert format_precio(0) == '$0,00'
    assert format_precio('s/d') == '$s/d'


def test_format_precio_con_tipo_raro_no_rompe():
    class Raro:
        def __format__(self, spec):
            if spec:
                raise RuntimeError('boom')
            return 'raro'

    assert format_precio(Raro()) == '$raro'


# --- medidas de la hoja y colores ---

@pytest.mark.parametrize('horizontal', [False, True])
@pytest.mark.parametrize('columnas', [1, 3, 4])
@pytest.mark.parametrize('visibles', [(True, True, True), (False, False, False)])
def test_medidas_hoja_hasta_filas_maximas_entran_en_la_hoja(horizontal, columnas, visibles):
    # Regresión: en horizontal con 4 filas la última fila se salía de la hoja.
    for filas in range(1, filas_maximas(horizontal, *visibles) + 1):
        m = medidas_hoja(horizontal, columnas, filas, *visibles)
        alto_util = m['alto'] - 2 * 10 - 19
        ocupado = filas * (m['caja_alto'] + m['alto_texto']) + m['gap_filas'] * (filas - 1)
        assert ocupado <= alto_util + 0.5, (filas, ocupado, alto_util)
        assert m['circulo'] <= m['caja_alto']


def test_filas_maximas_horizontal_con_todos_los_datos_es_menos_que_vertical():
    assert filas_maximas(False) == 4
    assert filas_maximas(True) < 4
    assert filas_maximas(True, False, False, False) >= filas_maximas(True)


def test_medidas_hoja_orientacion_cambia_ancho_y_alto():
    assert (medidas_hoja(False, 3, 2)['ancho'], medidas_hoja(False, 3, 2)['alto']) == (210, 297)
    assert (medidas_hoja(True, 3, 2)['ancho'], medidas_hoja(True, 3, 2)['alto']) == (297, 210)


def test_medidas_hoja_menos_datos_visibles_da_mas_lugar_a_la_foto():
    con_todo = medidas_hoja(False, 3, 3)
    sin_datos = medidas_hoja(False, 3, 3, mostrar_sku=False, mostrar_stock=False, mostrar_precio=False)
    assert sin_datos['caja_alto'] > con_todo['caja_alto']


def test_oscurecer_da_un_color_valido_y_mas_oscuro():
    assert oscurecer('#F29F05') == '#A96F04'
    assert oscurecer('#ffffff', 0.5) == '#808080'


# --- imágenes ---

def _png(color=(255, 0, 0), lado=900):
    buf = io.BytesIO()
    Image.new('RGB', (lado, lado), color).save(buf, format='PNG')
    return buf.getvalue()


def test_indice_zip_ignora_basura_y_separa_codigos_de_nombres():
    indice = indice_zip(_zip({
        'imagenes/00133.webp': b'a',
        'sub/G001.png': b'b',
        '__MACOSX/._G001.png': b'basura',
        'notas.txt': b'texto',
        'pulsera-quimica-x50-0.webp': b'c',
        'cinta-arco-de-globos-x5mts-1xijp-0.webp': b'd',
    }))
    assert indice['codigos']['133'] == 'imagenes/00133.webp'
    assert indice['exactos']['00133'] == 'imagenes/00133.webp'
    assert indice['exactos']['g001'] == 'sub/G001.png'
    assert indice['nombres']['pulsera-quimica-x50'] == 'pulsera-quimica-x50-0.webp'
    assert indice['nombres']['cinta-arco-de-globos-x5mts'] == 'cinta-arco-de-globos-x5mts-1xijp-0.webp'
    assert not any('notas' in f or '__MACOSX' in f for f in indice['exactos'].values())


def test_buscar_foto_prefiere_nombre_exacto_antes_que_codigo_sin_ceros():
    # Regresión con datos reales: "373.webp" son globos banana; el 00373 es un delantal con foto por nombre.
    indice = indice_zip(_zip({'373.webp': b'x', 'delantal-paisana-0.webp': b'y', '00491.webp': b'z', '0491.webp': b'w'}))
    assert buscar_foto('00373', 'DELANTAL PAISANA', indice) == 'delantal-paisana-0.webp'
    assert buscar_foto('00373', 'OTRO PRODUCTO', indice) == '373.webp'  # sin foto por nombre, sigue usando el código
    assert buscar_foto('00491', 'X', indice) == '00491.webp'            # el código exacto gana sobre "0491"


@pytest.mark.parametrize('sku,nombre,esperado', [
    ('00133', 'X', '00133.webp'),              # código exacto
    ('00113', 'X', '113.webp'),                # regresión: la foto no tenía los ceros adelante
    ('113', 'X', '113.webp'),
    ('G001', 'X', 'g001.png'),                 # sin distinguir mayúsculas
    ('999', 'PULSERA QUIMICA X50', 'pulsera-quimica-x50-0.webp'),                        # por nombre
    ('998', 'GLOBO 18" PRIMER AÑITO ROSA', 'globo-18-primer-anito-rosa-0.webp'),         # acentos y comillas
    ('997', 'PAÑUELO PATRIO BLANCO', 'panuelo-patrio-blanco-47x47-cm-0.webp'),           # prefijo único
    ('996', 'GLOBO METALIZADO', None),         # nombre corto: no adivina entre varias fotos
    ('995', 'PRODUCTO SIN FOTO', None),
])
def test_buscar_foto_por_codigo_sin_ceros_y_por_nombre(sku, nombre, esperado):
    indice = indice_zip(_zip({n: b'x' for n in [
        '00133.webp', '113.webp', 'g001.png', 'pulsera-quimica-x50-0.webp',
        'globo-18-primer-anito-rosa-0.webp', 'panuelo-patrio-blanco-47x47-cm-0.webp',
        'globo-metalizado-rojo-0.webp', 'globo-metalizado-azul-0.webp',
    ]}))
    assert buscar_foto(sku, nombre, indice) == esperado


def test_fotos_del_catalogo_achica_y_reporta_los_que_no_tienen_foto():
    archivo = _zip({'00133.png': _png(), '00133-bis.png': b'no es imagen'})
    df = pd.DataFrame({'SKU': ['00133', '777'], 'Nombre': ['Globo', 'Vela']})

    fotos, sin_foto = fotos_del_catalogo(archivo, df, indice_zip(archivo))

    assert sin_foto == ['777']
    assert fotos['00133'].startswith('data:image/jpeg;base64,')  # JPEG: entra al PDF sin recomprimir
    miniatura_png = Image.open(io.BytesIO(base64.b64decode(fotos['00133'].split(',', 1)[1])))
    assert max(miniatura_png.size) <= 480


def test_miniatura_transparente_queda_sobre_blanco():
    buf = io.BytesIO()
    Image.new('RGBA', (50, 50), (0, 0, 0, 0)).save(buf, format='PNG')
    uri = miniatura(buf.getvalue())
    img = Image.open(io.BytesIO(base64.b64decode(uri.split(',', 1)[1])))
    assert img.mode == 'RGB'
    assert img.getpixel((25, 25)) >= (250, 250, 250)


def test_miniatura_de_algo_que_no_es_imagen_devuelve_none():
    assert miniatura(b'no es una imagen') is None


def test_imagen_de_producto_usa_la_generica_local_sin_foto():
    assert imagen_de_producto('777', {}) == IMAGEN_SIN_FOTO
    assert IMAGEN_SIN_FOTO.startswith('data:image/svg+xml')  # nada de servicios externos
    assert imagen_de_producto('1', {'1': 'data:x'}) == 'data:x'


def test_indice_zip_rechaza_zip_demasiado_grande():
    with pytest.raises(ValueError):
        indice_zip(_zip({'a.png': b'x' * 100}), max_bytes=10)
    with pytest.raises(ValueError):
        indice_zip(_zip({'a.png': b'x', 'b.png': b'y'}), max_archivos=1)


def test_indice_zip_invalido_lanza_badzipfile():
    with pytest.raises(zipfile.BadZipFile):
        indice_zip(io.BytesIO(b'no es zip'))
