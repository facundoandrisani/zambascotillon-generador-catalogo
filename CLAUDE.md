# Catálogo Zambas Cotillón

App Streamlit que arma un catálogo PDF a partir de dos Excel del sistema de gestión (stock y precios) y un ZIP de fotos.
Repo: github.com/facundoandrisani/zambascotillon-generador-catalogo (rama `main`). Se usa desde Streamlit Community Cloud
(por eso `packages.txt` y `.streamlit/config.toml`).

## Estructura
- `app.py`: UI (barra lateral de personalización), arma el HTML de cada hoja a mano, vista previa con visor JS y PDF con WeasyPrint.
- `catalogo.py`: lógica pura de datos (leer/cruzar Excel, formato de precio, buscar foto por SKU). Todo lo testeable va acá.
- `style.css`: estilos de las **hojas del catálogo** (vista previa y PDF) y del visor (`@media screen`, no sale en el PDF).
  Cada `.pagina` mide una hoja A4 real en mm (`medidas_hoja` en catalogo.py), con un salto de página por hoja; el visor
  la achica con `zoom` para que entre. Así la vista previa es igual al PDF. Plantillas: clases `.tpl-*` en cada hoja;
  colores y medidas llegan como variables CSS desde app.py. En WeasyPrint evitar `max-height` en % dentro de flex (deforma).
- `ui.css` + `.streamlit/config.toml`: estilos de la **app en pantalla**. El tema (colores, fuentes Inter/Montserrat, radios)
  va en config.toml; ui.css solo cubre lo que el tema no puede. El botón principal lleva texto oscuro: blanco sobre el naranja da 2,2:1.
- `tests/`: pytest sobre `catalogo.py`.

## Comandos
- Correr: `streamlit run app.py`
- **Vista previa local (Windows):** `docker build -t zambas-dev -f Dockerfile.dev .` una vez; después la config `catalogo`
  de `.claude/launch.json` (o `docker run --rm -p 8501:8501 -v "${PWD}:/app" zambas-dev`). Recarga sola al guardar;
  cambios en config.toml requieren reiniciarla. `catalogo-muestras` además sirve Excel/ZIP de prueba en `/app/static`.
- Tests: `pytest` · Lint: `ruff check .`
- **En esta PC (Windows) pandas/numpy no cargan**: Smart App Control bloquea sus DLL. No desactivarlo.
  Verificar con Docker (igual que el CI):
  `docker run --rm -v "${PWD}:/src:ro" python:3.11-slim bash -c "cp -r /src /app && cd /app && apt-get update -qq && xargs -a packages.txt apt-get install -y -qq && pip install -q -r requirements.txt -r requirements-dev.txt && pytest -q -p no:cacheprovider && ruff check --no-cache ."`

## Datos de entrada (no obvio, el sistema los exporta así)
- Stock: encabezado en la fila 3 (`header=2`); columnas `Código Producto`, `Rubro`, `Stock Disponible`.
- Precios: encabezado en la fila 7 (`header=6`); columnas `Código`, `Producto`, `Precio De Venta Con IVA($)`.
- Fotos: el ZIP real (~1700 fotos, ~100 MB) mezcla nombres por código (`00133.webp`, a veces sin los ceros: `113.webp`)
  y por nombre de producto como los exporta la tienda (`pulsera-quimica-x50-0.webp`). `buscar_foto` prueba código
  (ignorando ceros a la izquierda), nombre exacto (slug) y prefijo único. Con los datos del 16/9: 696 de 985 con foto.
- Solo se achican a 480 px las fotos de productos del catálogo (`fotos_del_catalogo`), en **JPEG**: WeasyPrint mete
  los JPEG tal cual; WebP/PNG los guarda decodificados (el PDF real pesaba 72 MB, con JPEG 14 MB). Todo en memoria,
  una vez por ZIP+catálogo y por sesión (`cargar_fotos` en app.py). Productos sin foto: SVG local (`IMAGEN_SIN_FOTO`).
- La vista previa dibuja **una sola hoja** (con todo el catálogo en el iframe eran ~90 MB por interacción).
  Los botones de hoja usan `on_click`: cambiar `st.session_state.hoja` después de dibujar su campo da error.
- Los códigos se leen como texto (`dtype=str`) y se normalizan con `normalizar_sku` (quita "1001.0", vacíos → NA).
- Los Excel se leen y cruzan una sola vez por par de archivos (`cargar_catalogo` con `st.cache_data`), no en cada interacción.
- Si cambian los nombres de columna en el sistema, la app se rompe: actualizar `catalogo.py` y los tests.

## Convenciones
- Código, UI y commits en español.
- **Python 3.11 o más** (pandas 3 lo exige): CI, devcontainer y la app en Streamlit Cloud (se elige en *Advanced settings* al desplegar).
- Versiones fijadas en `requirements.txt`.
- WeasyPrint en Windows necesita GTK3; sin él la app muestra solo la vista previa (`WEASYPRINT_OK`).
- Todo texto del usuario o del Excel que va al HTML pasa por `esc()` (app.py).

## Pendientes conocidos
- Los productos se ordenan como texto ("Modelo 10" antes que "Modelo 2").
- PDF del catálogo completo (169 hojas): ~2,5 min y pico de ~1,3-1,8 GB de memoria en Docker; vigilar en Streamlit Cloud.
