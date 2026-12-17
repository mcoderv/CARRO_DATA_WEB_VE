# CARRO_DATA_WEB_VE

Web estática de CARRO_DATA_VE: muestra el reporte diario del mercado automotriz venezolano
leyendo los tres JSON públicos del pipeline con `fetch()`.

- URL: https://datos.maryendigital.com
- Datos: `https://datosve.maryendigital.com/publico/latest.json`, `history.json` y `health.json`
- Contrato de datos: v1 (ver el repositorio `mcoderv/CARRO_DATA_VE`, `docs/CONTRATO-DATOS.md`)
- Sin frameworks, sin CDNs y sin backend: todo vive en `public/index.html`

## Despliegue

El Worker de Cloudflare `carro-data-web-ve` está conectado a este repositorio (rama `main`) con
Workers Assets/Builds, comando de compilación vacío y deploy `npx wrangler deploy`. El archivo
`wrangler.jsonc` declara el nombre del Worker y la carpeta de assets `./public`.

Antes de que la página pueda leer los JSON, el bucket `conduce-publico` tiene que autorizar el
origen `https://datos.maryendigital.com` en su CORS. Mientras falte, la página muestra un mensaje
de error visible indicando que no se pudieron cargar los datos y que puede ser CORS o conexión.

## Vista previa local

`preview.py` sirve `public/` en http://localhost:8000 y descarga los tres JSON públicos a memoria
para servirlos en `/publico/...` (sin depender del CORS para localhost):

```cmd
python preview.py
```

Opcional: `python preview.py --port 8001` y `python preview.py --fixture ruta\fixture.json`.
No forma parte de `public/` ni del despliegue.
