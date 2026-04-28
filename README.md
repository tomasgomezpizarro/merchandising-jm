# Merchandising JM

Sitio estático que lee productos desde Google Drive (planilla + carpetas con imágenes) y publica un catálogo con botón "Pedir por WhatsApp".

## Estructura

```
.
├── build.py          # genera dist/ desde Drive
├── config.py         # IDs de Drive, número de WhatsApp, título
├── templates/        # HTML (Jinja2)
├── static/           # CSS y assets
└── dist/             # output del build (ignorado en git)
```

## Cómo correr el build

```bash
pip install -r requirements.txt
GOOGLE_CREDENTIALS=/ruta/a/google-credentials.json python build.py
```

Si no se setea `GOOGLE_CREDENTIALS`, usa `/home/pajaro/.openclaw/workspace/google-credentials.json` por defecto.

El output queda en `dist/`. Para ver localmente:

```bash
python -m http.server -d dist 8000
# abrir http://localhost:8000
```

## Flujo de actualización

1. Editar la planilla "Datos Merchandising" (columnas relevantes: **Producto**, **Precio de Venta**, **Descripcion web**).
2. Subir/cambiar imágenes en la subcarpeta del producto en Drive.
3. Re-correr `python build.py` (o el deploy automático si está configurado).

## Cómo matchea productos con carpetas

`build.py` busca en la carpeta raíz una subcarpeta cuyo nombre comparta palabras significativas (>2 letras) con el nombre del producto. Tolera typos cortos y diferencias de mayúsculas/acentos. Si no encuentra, deja el producto sin imágenes y lo loggea.

## Productos sin foto

Si una subcarpeta solo tiene PDFs, el build convierte la primera página(s) del PDF a JPG (200 dpi) usando `pdftoppm`. Cuando se sube una imagen real al Drive, esta tiene prioridad y se usa esa.

## Datos privados

La planilla tiene columnas internas (proveedor, contacto, precio compra, observaciones) — el sitio **no las muestra**. Solo se exponen: nombre, precio de venta y la columna `Descripcion web`.

## Dependencias del sistema

- Python 3.10+
- `pdftoppm` (paquete `poppler-utils`)
