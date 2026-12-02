# Catálogo Zambas Cotillón

App Streamlit que genera catálogos PDF para Zambas Cotillón a partir de un Excel de stock, un Excel de precios y un ZIP de fotos. El PDF se genera con WeasyPrint.

- `app.py`: interfaz, armado del HTML de cada hoja, vista previa y PDF.
- `catalogo.py`: lectura y cruce de los Excel, formato de precio, fotos del ZIP por código (con tests en `tests/`).

## Requisitos

- Python 3.11+ (pandas 3 no instala en versiones anteriores). En Streamlit Cloud se elige en *Advanced settings* al desplegar.
- Linux: los paquetes de sistema listados en `packages.txt`.
- Windows: GTK3 para que WeasyPrint pueda generar el PDF. Sin GTK3 funciona solo la vista previa.

## Instalación (PowerShell)

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt -r requirements-dev.txt
```

## Correr la app

```powershell
streamlit run app.py
```

## Tests y lint

```powershell
pytest
ruff check .
```

## Formato de los archivos de entrada

**Excel de stock**
- Encabezados en la fila 3.
- Columnas: `Código Producto`, `Rubro`, `Stock Disponible`.

**Excel de precios**
- Encabezados en la fila 7.
- Columnas: `Código`, `Producto`, `Precio De Venta Con IVA($)`.

**ZIP de fotos**
- El nombre de cada archivo (sin extensión) es el código del producto.
