import base64
import io
import zipfile

import pandas as pd
import pytest

from catalogo import (
    IMAGEN_SIN_FOTO,
    armar_catalogo,
    extraer_zip_imagenes,
    format_precio,
    leer_excels,
    normalizar_sku,
    obtener_imagen_base64,
)


def _stock(filas):
    return pd.DataFrame(filas, columns=['Código Producto', 'Rubro', 'Stock Disponible'])


def _precios(filas):
    return pd.DataFrame(filas, columns=['Código', 'Producto', 'Precio De Venta Con IVA($)'])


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


def test_format_precio_estilo_argentino():
    assert format_precio(1234.5) == '$1.234,50'
    assert format_precio(0) == '$0,00'
    assert format_precio('s/d') == '$s/d'


def test_leer_excels_respeta_filas_de_encabezado():
    def excel(filas_basura, encabezado, datos):
        buf = io.BytesIO()
        filas = [['basura']] * filas_basura + [encabezado] + datos
        pd.DataFrame(filas).to_excel(buf, header=False, index=False)
        buf.seek(0)
        return buf

    stock = excel(2, ['Código Producto', 'Rubro', 'Stock Disponible'], [['A1', 'globos', 4]])
    precios = excel(6, ['Código', 'Producto', 'Precio De Venta Con IVA($)'], [['A1', 'Globo', 10]])

    df_stock, df_precio = leer_excels(stock, precios)
    cat = armar_catalogo(df_stock, df_precio)

    assert list(cat['SKU']) == ['A1']


def test_obtener_imagen_busca_por_sku_sin_importar_mayusculas(tmp_path):
    sub = tmp_path / 'fotos'
    sub.mkdir()
    (sub / 'Ab12.JPG').write_bytes(b'img')

    uri = obtener_imagen_base64(' ab12 ', tmp_path)

    assert uri == 'data:image/jpeg;base64,' + base64.b64encode(b'img').decode()


def test_normalizar_sku_quita_punto_cero_de_columnas_float():
    serie = pd.Series([1001.0, None, ' AB-1 ', '0012', 7])
    assert list(normalizar_sku(serie).fillna('<NA>')) == ['1001', '<NA>', 'AB-1', '0012', '7']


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


def test_leer_excels_acepta_precios_en_xls(tmp_path):
    xlwt = pytest.importorskip('xlwt')
    libro = xlwt.Workbook()
    hoja = libro.add_sheet('Precios')
    for i, valor in enumerate(['Código', 'Producto', 'Precio De Venta Con IVA($)']):
        hoja.write(6, i, valor)
    for i, valor in enumerate([1001, 'Globo', 99.5]):
        hoja.write(7, i, valor)
    ruta_xls = tmp_path / 'precios.xls'
    libro.save(str(ruta_xls))

    buf = io.BytesIO()
    filas = [['x']] * 2 + [['Código Producto', 'Rubro', 'Stock Disponible'], [1001, 'globos', 2]]
    pd.DataFrame(filas).to_excel(buf, header=False, index=False)
    buf.seek(0)

    cat = armar_catalogo(*leer_excels(buf, ruta_xls))
    assert list(cat['SKU']) == ['1001']
    assert list(cat['Precio']) == [99.5]


def _zip(archivos):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        for nombre, data in archivos.items():
            z.writestr(nombre, data)
    buf.seek(0)
    return buf


def test_extraer_zip_solo_imagenes_planas_y_limpia_lo_anterior(tmp_path):
    destino = tmp_path / 'fotos'
    destino.mkdir()
    (destino / 'VIEJA.png').write_bytes(b'old')

    n = extraer_zip_imagenes(_zip({
        'sub/G001.png': b'a',
        '../../escape.jpg': b'b',
        '__MACOSX/._G001.png': b'c',
        'notas.txt': b'd',
    }), destino)

    assert n == 2
    assert sorted(p.name for p in destino.iterdir()) == ['G001.png', 'escape.jpg']
    assert not (tmp_path / 'escape.jpg').exists()


def test_extraer_zip_rechaza_zip_demasiado_grande(tmp_path):
    with pytest.raises(ValueError):
        extraer_zip_imagenes(_zip({'a.png': b'x' * 100}), tmp_path / 'f', max_bytes=10)
    with pytest.raises(ValueError):
        extraer_zip_imagenes(_zip({'a.png': b'x', 'b.png': b'y'}), tmp_path / 'f', max_archivos=1)


def test_extraer_zip_invalido_lanza_badzipfile(tmp_path):
    with pytest.raises(zipfile.BadZipFile):
        extraer_zip_imagenes(io.BytesIO(b'no es zip'), tmp_path / 'f')


def test_format_precio_con_tipo_raro_no_rompe():
    class Raro:
        def __format__(self, spec):
            if spec:
                raise RuntimeError('boom')
            return 'raro'

    assert format_precio(Raro()) == '$raro'


def test_obtener_imagen_sin_foto_devuelve_placeholder(tmp_path):
    assert obtener_imagen_base64('nada', tmp_path) == IMAGEN_SIN_FOTO
    assert obtener_imagen_base64('nada', tmp_path / 'no-existe') == IMAGEN_SIN_FOTO
