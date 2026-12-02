import base64
import io
import zipfile

import pandas as pd
import pytest

from catalogo import (
    IMAGEN_SIN_FOTO,
    armar_catalogo,
    filas_maximas,
    format_precio,
    imagen_de_producto,
    imagenes_de_zip,
    leer_excels,
    medidas_hoja,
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

def test_imagenes_de_zip_indexa_solo_imagenes_por_sku():
    indice = imagenes_de_zip(_zip({
        'sub/Ab12.JPG': b'img',
        '__MACOSX/._Ab12.JPG': b'basura',
        'notas.txt': b'texto',
        'G001.png': b'png',
    }))

    assert sorted(indice) == ['ab12', 'g001']
    assert indice['ab12'] == 'data:image/jpeg;base64,' + base64.b64encode(b'img').decode()


def test_imagen_de_producto_busca_sin_importar_mayusculas_ni_espacios():
    indice = imagenes_de_zip(_zip({'Ab12.png': b'x'}))
    assert imagen_de_producto(' AB12 ', indice).startswith('data:image/png;base64,')
    assert imagen_de_producto('nada', indice) == IMAGEN_SIN_FOTO
    assert imagen_de_producto('nada', {}) == IMAGEN_SIN_FOTO


def test_imagenes_de_zip_rechaza_zip_demasiado_grande():
    with pytest.raises(ValueError):
        imagenes_de_zip(_zip({'a.png': b'x' * 100}), max_bytes=10)
    with pytest.raises(ValueError):
        imagenes_de_zip(_zip({'a.png': b'x', 'b.png': b'y'}), max_archivos=1)


def test_imagenes_de_zip_invalido_lanza_badzipfile():
    with pytest.raises(zipfile.BadZipFile):
        imagenes_de_zip(io.BytesIO(b'no es zip'))
