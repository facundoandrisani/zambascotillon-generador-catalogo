import base64
import hashlib
import html
import io
import os
import zipfile

import streamlit as st

from catalogo import (
    armar_catalogo,
    filas_maximas,
    format_precio,
    fotos_del_catalogo,
    imagen_de_producto,
    indice_zip,
    leer_excels,
    medidas_hoja,
    oscurecer,
)

# --- IMPORTACIÓN SEGURA DE WEASYPRINT ---
try:
    from weasyprint import HTML
    WEASYPRINT_OK = True
except Exception:
    WEASYPRINT_OK = False

dir_base = os.path.dirname(__file__)
_icono = os.path.join(dir_base, "logo.png")
st.set_page_config(page_title="Catálogo Zambas", page_icon=_icono if os.path.exists(_icono) else None, layout="wide")


def leer_texto(nombre):
    ruta = os.path.join(dir_base, nombre)
    if not os.path.exists(ruta):
        return ""
    with open(ruta, "r", encoding="utf-8") as f:
        return f.read()


# ui.css: estilos de la app en pantalla. style.css: estilos del catálogo (vista previa y PDF).
st.markdown(f"<style>{leer_texto('ui.css')}</style>", unsafe_allow_html=True)

# --- LOGO ---
posibles_logos = [
    os.path.join(dir_base, "logo.png"),
    os.path.join(dir_base, "assets", "logo.png"),
    os.path.join(dir_base, "logo.jpg")
]
LOGO_B64 = ""
PATH_LOGO_VALIDO = None
for p in posibles_logos:
    if os.path.exists(p):
        PATH_LOGO_VALIDO = p
        with open(p, "rb") as f:
            LOGO_B64 = f"data:image/png;base64,{base64.b64encode(f.read()).decode('utf-8')}"
        break

# --- ENCABEZADO ---
col_logo, col_titulo = st.columns([1, 14], vertical_alignment="center")
with col_logo:
    if PATH_LOGO_VALIDO:
        st.image(PATH_LOGO_VALIDO, width=64)
with col_titulo:
    st.markdown(
        '<h1 class="z-header-titulo">Catálogo Zambas</h1>'
        '<p class="z-header-bajada">Armá el catálogo en PDF con el stock, los precios y las fotos de tus productos.</p>',
        unsafe_allow_html=True,
    )

# --- OPCIONES (los textos se usan también en la lógica de armado) ---
PORTADA_CENTRADA = "Centrada"
PORTADA_FONDO = "Fondo completo"
PORTADA_SIN_IMAGEN = "Sin imagen"
FONDO_PASTEL = "Pasteles variados"
FONDO_UNICO = "Un solo color"
FONDO_BLANCO = "Sin fondo"
FOTO_CONTAIN = "Entera, sin recortar"
FOTO_COVER = "Llenar el recuadro (recorta)"
# Nombre visible -> (clase CSS en style.css, descripción corta)
PLANTILLAS = {
    "Zambas Oficial": ("tpl-oficial", "Montserrat, fotos en círculo y precio en pastilla."),
    "Grilla Comercial": ("tpl-comercial", "Tarjetas con borde, encabezado en color: ideal para muchos productos."),
    "Editorial": ("tpl-editorial", "Títulos con serif, texto a la izquierda y precio sin fondo."),
    "Minimalista": ("tpl-minimal", "Mucho aire, tipografía chica y sin pastillas."),
}

# --- BARRA LATERAL: DISEÑO DEL CATÁLOGO ---
with st.sidebar:
    st.header("Diseño del catálogo")
    st.caption("Los cambios se ven al instante en la vista previa.")

    with st.expander("Plantilla", expanded=True):
        plantilla = st.selectbox("Estilo", list(PLANTILLAS))
        clase_tpl, desc_tpl = PLANTILLAS[plantilla]
        st.caption(desc_tpl)
        orientacion = st.radio("Orientación", ["Vertical", "Horizontal"], horizontal=True)
        horizontal = orientacion == "Horizontal"

    with st.expander("Portada"):
        incluir_portada = st.checkbox("Incluir portada", value=True)
        subtitulo_portada = "Catálogo Oficial de Productos"
        archivo_portada = None
        modo_img_portada = PORTADA_CENTRADA
        if incluir_portada:
            subtitulo_portada = st.text_input("Bajada", value="Catálogo Oficial de Productos")
            archivo_portada = st.file_uploader(
                "Imagen de portada (opcional)", type=['png', 'jpg', 'jpeg'],
                help="Si no subís una, se usa el logo de Zambas.",
            )
            modo_img_portada = st.radio(
                "Imagen", [PORTADA_CENTRADA, PORTADA_FONDO, PORTADA_SIN_IMAGEN], horizontal=True,
            )

    with st.expander("Colores"):
        color_fondo_hoja = st.color_picker("Fondo de la hoja", value="#FFFFFF")
        color_texto_principal = st.color_picker("Títulos y textos", value="#1A1A1A")
        color_precio_bg = st.color_picker("Color principal y precio", value="#F29F05")
        color_precio_txt = st.color_picker("Texto del precio", value="#FFFFFF")
        modo_fondo_tarjetas = st.selectbox("Fondo de las fotos", [FONDO_PASTEL, FONDO_UNICO, FONDO_BLANCO])
        color_tarjeta_custom = (
            st.color_picker("Color del fondo de las fotos", value="#FFF9F2")
            if modo_fondo_tarjetas == FONDO_UNICO else "#FFF9F2"
        )

    with st.expander("Grilla y fotos"):
        num_cols = st.slider("Productos por fila", 1, 4, 3)
        # En horizontal entran menos filas: el máximo sale de las medidas reales de la hoja.
        max_filas = filas_maximas(horizontal)
        st.session_state.filas = min(st.session_state.get("filas", 2), max_filas)
        num_rows = st.slider(
            "Filas por hoja", 1, max_filas, key="filas",
            help=f"En horizontal entran hasta {max_filas} filas." if horizontal else None,
        )
        prods_por_pagina = num_cols * num_rows
        fit_imagen = st.radio("Foto del producto", [FOTO_CONTAIN, FOTO_COVER])
        object_fit_css = "contain" if fit_imagen == FOTO_CONTAIN else "cover"
        usar_circulo_foto = st.checkbox("Foto dentro de un círculo blanco", value=True)
        mostrar_logo_header = st.checkbox("Logo en el encabezado de cada hoja", value=True)

    with st.expander("Textos y datos"):
        titulo_pdf = st.text_input("Marca en portada y encabezados", value="ZAMBAS")
        mostrar_sku = st.checkbox("Mostrar código", value=True)
        mostrar_stock = st.checkbox("Mostrar estado de stock", value=True)
        mostrar_precio = st.checkbox("Mostrar precio", value=True)

PASTEL_COLORS = ["#FDEEF0", "#EEF2FD", "#EDF7ED", "#FFF5EA", "#F5EEFA", "#EBF7F8"]


def esc(valor):
    """Escapa cualquier texto del usuario o del Excel antes de meterlo en el HTML."""
    return html.escape(str(valor))


def paso(numero, titulo):
    st.markdown(f'<span class="z-paso">Paso {numero}</span>', unsafe_allow_html=True)
    st.subheader(titulo, anchor=False)


@st.cache_data(max_entries=4)
def cargar_catalogo(bytes_stock, bytes_precio):
    """Lee y cruza los Excel solo cuando cambian los archivos, no en cada interacción."""
    return armar_catalogo(*leer_excels(io.BytesIO(bytes_stock), io.BytesIO(bytes_precio)))


def cargar_fotos(archivo_zip, df):
    """Miniaturas {sku: data URI} de los productos del catálogo y la lista de los que no tienen foto.

    Se guardan en la sesión y se rehacen solo cuando cambia el ZIP o el catálogo, no en cada interacción.
    Viven en la memoria de cada sesión: no hay archivos en disco ni fotos compartidas entre usuarios.
    """
    clave = (archivo_zip.file_id if archivo_zip else None, hashlib.sha1("|".join(df['SKU']).encode()).hexdigest())
    if st.session_state.get("fotos_clave") != clave:
        st.session_state.fotos_clave = clave
        st.session_state.zip_error = None
        st.session_state.fotos, st.session_state.sin_foto = {}, list(df['SKU'])
        if archivo_zip:
            try:
                with st.spinner("Buscando las fotos de cada producto…"):
                    indice = indice_zip(archivo_zip)
                    st.session_state.fotos, st.session_state.sin_foto = fotos_del_catalogo(archivo_zip, df, indice)
            except (ValueError, zipfile.BadZipFile) as e:
                st.session_state.zip_error = str(e)
    if st.session_state.zip_error:
        st.error(f"No se pudo usar el ZIP de fotos: {st.session_state.zip_error} Probá con otro ZIP o seguí sin fotos.")
    return st.session_state.fotos, st.session_state.sin_foto


src_portada = LOGO_B64
if archivo_portada is not None:
    b64 = base64.b64encode(archivo_portada.getvalue()).decode()
    src_portada = f"data:{archivo_portada.type};base64,{b64}"

# --- LAYOUT PRINCIPAL: PASOS A LA IZQUIERDA, VISTA PREVIA A LA DERECHA ---
col_left, col_right = st.columns([5, 7], gap="large")

with col_left:
    with st.container(border=True):
        paso(1, "Cargá los archivos")
        archivo_stock = st.file_uploader(
            "Excel de stock", type=['xlsx'],
            help="El reporte de stock del sistema: encabezados en la fila 3, con Código Producto, Rubro y Stock Disponible.",
        )
        archivo_precio = st.file_uploader(
            "Excel de precios", type=['xls', 'xlsx'],
            help="La lista de precios del sistema: encabezados en la fila 7, con Código, Producto y Precio De Venta Con IVA($).",
        )
        archivo_zip = st.file_uploader(
            "Fotos en ZIP (opcional)", type=['zip'],
            help="Cada foto se llama como el código del producto (00133.webp o 133.webp) "
                 "o como el nombre del producto (pulsera-quimica-x50.webp).",
        )

listo = bool(archivo_stock and archivo_precio)

if not listo:
    with col_left:
        for numero, titulo in ((2, "Elegí los rubros"), (3, "Descargá el PDF")):
            with st.container(border=True):
                paso(numero, titulo)
                st.caption("Se habilita cuando cargues los dos Excel.")
    with col_right:
        faltan = [n for n, a in (("el Excel de stock", archivo_stock), ("el Excel de precios", archivo_precio)) if not a]
        items = "".join(f"<li>Subí {n}.</li>" for n in faltan)
        st.markdown(
            '<div class="z-vacio">'
            '<h3>La vista previa aparece acá</h3>'
            '<p>Con los dos Excel cargados vas a ver cada hoja del catálogo tal como sale en el PDF.</p>'
            f'<ol>{items}</ol>'
            '</div>',
            unsafe_allow_html=True,
        )
    st.stop()

df_catalogo = cargar_catalogo(archivo_stock.getvalue(), archivo_precio.getvalue())
todos_rubros = list(df_catalogo['Rubro'].unique())
with col_left:
    imagenes, skus_sin_foto = cargar_fotos(archivo_zip, df_catalogo)
    if archivo_zip and not st.session_state.zip_error:
        con_foto = len(df_catalogo) - len(skus_sin_foto)
        with st.expander(f"Fotos: {con_foto} de {len(df_catalogo)} productos ({len(skus_sin_foto)} sin foto)"):
            st.caption(
                "Se busca la foto por código (con o sin ceros adelante) y, si no está, por el nombre del producto. "
                "Los productos sin foto salen con una imagen genérica."
            )
            if skus_sin_foto:
                faltan = df_catalogo[df_catalogo['SKU'].isin(skus_sin_foto)][['SKU', 'Nombre', 'Rubro']]
                st.dataframe(faltan, hide_index=True, use_container_width=True, height=240)
                st.download_button(
                    "Descargar lista de productos sin foto (CSV)",
                    faltan.to_csv(index=False).encode("utf-8-sig"),
                    file_name="productos_sin_foto.csv", mime="text/csv",
                )

with col_left:
    with st.container(border=True):
        paso(2, "Elegí los rubros")

        for r in todos_rubros:
            if f"chk_{r}" not in st.session_state:
                st.session_state[f"chk_{r}"] = True
        if 'master_toggle' not in st.session_state:
            st.session_state.master_toggle = True

        def on_master_toggle():
            val = st.session_state.master_toggle
            for r in todos_rubros:
                st.session_state[f"chk_{r}"] = val

        def on_individual_toggle():
            st.session_state.master_toggle = all(st.session_state.get(f"chk_{r}", False) for r in todos_rubros)

        st.toggle("Todos los rubros", key="master_toggle", on_change=on_master_toggle)

        cols = st.columns(2)
        rubros_elegidos = []
        for idx, rubro in enumerate(todos_rubros):
            with cols[idx % 2]:
                if st.checkbox(rubro, key=f"chk_{rubro}", on_change=on_individual_toggle):
                    rubros_elegidos.append(rubro)

# --- ARMADO DEL CATÁLOGO (HTML de cada hoja) ---
css_content = leer_texto("style.css")

# Medidas reales de la hoja (mm): las mismas para la vista previa y el PDF.
med = medidas_hoja(horizontal, num_cols, num_rows, mostrar_sku, mostrar_stock, mostrar_precio)
foto_css = (
    ".imagen-producto { width: 100%; height: 100%; max-width: none; max-height: none; object-fit: cover; }"
    if object_fit_css == "cover" else ".imagen-producto { object-fit: contain; }"
)
dynamic_css = f"""
{css_content}
@page {{ size: A4 {"landscape" if horizontal else "portrait"}; margin: 0; }}
.pagina {{
    --hoja-ancho: {med['ancho']}mm; --hoja-alto: {med['alto']}mm;
    --caja-alto: {med['caja_alto']}mm; --circulo: {med['circulo']}mm;
    --gap-filas: {med['gap_filas']}mm; --gap-columnas: {med['gap_columnas']}mm;
    --portada-img-alto: {med['portada_img_alto']}mm;
    --fondo: {color_fondo_hoja}; --tinta: {color_texto_principal};
    --acento: {color_precio_bg}; --acento-texto: {color_precio_txt}; --acento-fuerte: {oscurecer(color_precio_bg)};
}}
.grilla {{ grid-template-columns: repeat({num_cols}, minmax(0, 1fr)); }}
{foto_css}
"""

titulo_html = esc(titulo_pdf)
subtitulo_html = esc(subtitulo_portada)

paginas_html = []
if incluir_portada:
    if modo_img_portada == PORTADA_FONDO and src_portada:
        paginas_html.append(f"""
        <div class="pagina portada portada-fullbleed {clase_tpl}" style="background-image: url('{src_portada}');">
            <div class="portada-overlay">
                <div class="titulo-portada">{titulo_html}</div>
                <div class="subtitulo-portada">{subtitulo_html}</div>
            </div>
        </div>""")
    else:
        img_html = f'<img class="img-portada" src="{src_portada}" alt="">' if (src_portada and modo_img_portada == PORTADA_CENTRADA) else ''
        paginas_html.append(f"""
        <div class="pagina portada {clase_tpl}">
            <div class="titulo-portada">{titulo_html}</div>
            <div class="subtitulo-portada">{subtitulo_html}</div>
            {img_html}
        </div>""")

df_exportar = df_catalogo[df_catalogo['Rubro'].isin(rubros_elegidos)]
header_logo_tag = f'<img class="header-logo-img" src="{LOGO_B64}" alt="">' if (LOGO_B64 and mostrar_logo_header) else ''

for rubro, df_rubro in df_exportar.groupby('Rubro'):
    productos = list(df_rubro.iterrows())
    for page_idx in range(0, len(productos), prods_por_pagina):
        chunk_productos = productos[page_idx:page_idx + prods_por_pagina]

        h_code = f'<div class="pagina {clase_tpl}">'
        header_title = " — ".join(esc(t) for t in (titulo_pdf, rubro) if t)
        h_code += f'<div class="header-cat"><h1>{header_title}</h1>{header_logo_tag}</div>'
        h_code += '<div class="grilla">'

        for prod_idx, (_, row) in enumerate(chunk_productos):
            sku_str = str(row['SKU']).strip()
            src_imagen = imagen_de_producto(sku_str, imagenes)
            precio_fmt = format_precio(row['Precio'])

            if modo_fondo_tarjetas == FONDO_PASTEL:
                bg_color = PASTEL_COLORS[(page_idx + prod_idx) % len(PASTEL_COLORS)]
            elif modo_fondo_tarjetas == FONDO_UNICO:
                bg_color = color_tarjeta_custom
            else:
                bg_color = "transparent"

            txt_stock = "Stock Disponible" if row['Stock'] > 10 else "Últimas unidades"
            clase_stock = "stock-verde" if row['Stock'] > 10 else "stock-naranja"

            h_code += '<div class="tarjeta">'
            h_code += f'<div class="box-imagen" style="background-color: {bg_color};">'
            img_tag = f'<img class="imagen-producto" src="{src_imagen}" alt="{esc(row["Nombre"])}">'
            h_code += f'<div class="circulo-imagen">{img_tag}</div>' if usar_circulo_foto else img_tag
            h_code += '</div>'
            h_code += f'<div class="titulo">{esc(row["Nombre"])}</div>'

            if mostrar_sku:
                h_code += f'<div class="sku">COD: {esc(sku_str)}</div>'
            if mostrar_stock:
                h_code += f'<div class="{clase_stock}">{txt_stock}</div>'
            if mostrar_precio:
                h_code += f'<div class="precio-pill">{precio_fmt}</div>'

            h_code += '</div>'

        h_code += '</div></div>'
        paginas_html.append(h_code)

total_hojas = len(paginas_html)
html_full = f'<!DOCTYPE html><html lang="es"><head><meta charset="utf-8"><style>{dynamic_css}</style></head><body>{"".join(paginas_html)}</body></html>'
firma_pdf = hashlib.sha256(html_full.encode("utf-8")).hexdigest()

with col_left:
    with st.container(border=True):
        paso(3, "Descargá el PDF")
        c1, c2, c3 = st.columns(3)
        c1.metric("Rubros", len(rubros_elegidos))
        c2.metric("Productos", len(df_exportar))
        c3.metric("Hojas", total_hojas)

        if not WEASYPRINT_OK:
            st.info("En esta computadora no se puede generar el PDF: falta GTK3, que usa WeasyPrint. La vista previa funciona igual.")
        elif not rubros_elegidos:
            st.caption("Elegí al menos un rubro para generar el PDF.")
        else:
            # Un solo botón a la vez: "Generar" se reemplaza por "Descargar" cuando el PDF coincide con lo que se ve.
            pdf_listo = st.session_state.get("pdf_firma") == firma_pdf
            hueco_generar = st.empty()
            if not pdf_listo and hueco_generar.button("Generar PDF", type="primary", use_container_width=True):
                hueco_generar.empty()
                with st.spinner("Generando el PDF…"):
                    buffer = io.BytesIO()
                    HTML(string=html_full).write_pdf(buffer)
                st.session_state.pdf_bytes = buffer.getvalue()
                st.session_state.pdf_firma = firma_pdf
                pdf_listo = True
            if pdf_listo:
                st.download_button(
                    "Descargar Catalogo_ZAMBAS.pdf", data=st.session_state.pdf_bytes,
                    file_name="Catalogo_ZAMBAS.pdf", mime="application/pdf",
                    type="primary", use_container_width=True,
                )
                st.caption("Si cambiás algo del diseño o de los rubros, vas a tener que generarlo de nuevo.")

# --- VISTA PREVIA ---
with col_right:
    st.subheader("Vista previa", anchor=False)
    if total_hojas == 0:
        st.markdown(
            '<div class="z-vacio"><h3>No hay hojas para mostrar</h3>'
            '<p>Elegí al menos un rubro o activá la portada.</p></div>',
            unsafe_allow_html=True,
        )
    else:
        # Solo se dibuja la hoja que se está mirando: con todo el catálogo (cientos de hojas con fotos)
        # mandar todas al navegador en cada interacción eran ~90 MB.
        st.session_state.hoja = min(max(st.session_state.get("hoja", 1), 1), total_hojas)

        def mover_hoja(paso):  # callback: corre antes de dibujar el campo "hoja", así se puede cambiar su valor
            st.session_state.hoja = min(max(st.session_state.hoja + paso, 1), total_hojas)

        n1, n2, n3 = st.columns([1, 3, 1], vertical_alignment="bottom")
        n1.button("‹", help="Hoja anterior", disabled=st.session_state.hoja <= 1, use_container_width=True,
                  on_click=mover_hoja, args=(-1,))
        n2.number_input(f"Hoja (de {total_hojas})", 1, total_hojas, key="hoja")
        n3.button("›", help="Hoja siguiente", disabled=st.session_state.hoja >= total_hojas, use_container_width=True,
                  on_click=mover_hoja, args=(1,))
        visor_html = f"""
        <!DOCTYPE html>
        <html lang="es">
        <head><meta charset="utf-8"><style>{dynamic_css}</style></head>
        <body class="visor">
            <div class="page-item">{paginas_html[st.session_state.hoja - 1]}</div>
            <script>
                // La hoja mide su tamaño A4 real; acá se achica para que entre en el ancho disponible.
                var anchoHojaPx = {med['ancho'] * 96 / 25.4:.1f};
                function ajustar() {{
                    var escala = Math.min(1, (document.body.clientWidth - 32) / anchoHojaPx);
                    document.querySelectorAll('.pagina').forEach(function (p) {{ p.style.zoom = escala; }});
                }}
                window.addEventListener('resize', ajustar);
                ajustar();
            </script>
        </body>
        </html>
        """
        st.iframe(visor_html, height="content")
