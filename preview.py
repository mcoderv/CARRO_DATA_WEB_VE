"""Vista previa local de CARRO_DATA_WEB_VE.

Sirve `public/` en http://localhost:8000 y descarga los tres JSON públicos
(`latest.json`, `history.json`, `health.json`) a memoria para servirlos en
`/publico/...` sin depender del CORS del bucket para localhost.

Uso:
    python preview.py
    python preview.py --port 8001
    python preview.py --fixture fixtures/dia.json

`--fixture` acepta:
  - un directorio con latest.json, history.json y health.json;
  - un JSON con forma {"latest": {...}, "history": {...}, "health": {...}};
  - un latest.json suelto (los otros dos se sirven como 404 si no existen junto a él).
No escribe nada en el repositorio ni se despliega (vive fuera de `public/`).
"""

from __future__ import annotations

import argparse
import http.server
import json
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parent
PUBLICO = RAIZ / "public"
URL_DATOS = "https://datosve.maryendigital.com/publico/"
NOMBRES = ("latest.json", "history.json", "health.json")
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)

# Respuestas en memoria: nombre -> (bytes, content_type) o None si falló.
RESPUESTAS: dict[str, tuple[bytes, str] | None] = {}
ERRORES_DESCARGA: dict[str, str] = {}
LOCK = threading.Lock()


def descargar_json(nombre: str) -> tuple[bytes | None, str | None]:
    """Descarga un JSON público con User-Agent de navegador."""
    url = URL_DATOS + nombre
    peticion = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(peticion, timeout=20) as respuesta:
            datos = respuesta.read()
        json.loads(datos.decode("utf-8"))
        return datos, None
    except (urllib.error.URLError, TimeoutError, ValueError, OSError) as error:
        return None, f"{url}: {error}"


def cargar_fixture(ruta: Path) -> dict[str, Any]:
    """Carga un fixture local y devuelve un mapa nombre -> objeto JSON."""
    if ruta.is_dir():
        resultado: dict[str, Any] = {}
        for nombre in NOMBRES:
            archivo = ruta / nombre
            if archivo.is_file():
                resultado[nombre] = json.loads(archivo.read_text(encoding="utf-8"))
        if not resultado:
            raise ValueError(f"El directorio {ruta} no contiene latest.json, history.json ni health.json")
        return resultado

    datos = json.loads(ruta.read_text(encoding="utf-8"))
    if isinstance(datos, dict) and "latest" in datos and isinstance(datos["latest"], dict):
        resultado = {}
        for clave in ("latest", "history", "health"):
            if datos.get(clave) is not None:
                resultado[f"{clave}.json"] = datos[clave]
        return resultado
    if isinstance(datos, dict) and "meta" in datos and "mercado" in datos:
        resultado = {"latest.json": datos}
        hermano_hist = ruta.parent / "history.json"
        hermano_health = ruta.parent / "health.json"
        if hermano_hist.is_file() and hermano_hist != ruta:
            resultado["history.json"] = json.loads(hermano_hist.read_text(encoding="utf-8"))
        if hermano_health.is_file() and hermano_health != ruta:
            resultado["health.json"] = json.loads(hermano_health.read_text(encoding="utf-8"))
        return resultado
    raise ValueError(f"Fixture no reconocido: {ruta}")


def preparar_fixture(ruta: Path) -> None:
    """Carga el fixture en memoria."""
    try:
        mapa = cargar_fixture(ruta)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        raise SystemExit(f"[preview] ERROR: no se pudo leer el fixture {ruta}: {error}")
    with LOCK:
        ERRORES_DESCARGA.clear()
        for nombre in NOMBRES:
            if nombre in mapa:
                datos = json.dumps(mapa[nombre], ensure_ascii=False).encode("utf-8")
                RESPUESTAS[nombre] = (datos, "application/json; charset=utf-8")
            else:
                RESPUESTAS[nombre] = None
                ERRORES_DESCARGA[nombre] = f"no está en el fixture {ruta}"


def preparar_descarga() -> None:
    """Descarga los tres JSON públicos a memoria."""
    for nombre in NOMBRES:
        datos, error = descargar_json(nombre)
        with LOCK:
            if datos is None:
                RESPUESTAS[nombre] = None
                ERRORES_DESCARGA[nombre] = error or "error desconocido"
                print(f"[preview] ERROR: no se pudo descargar {nombre}: {error}", file=sys.stderr)
            else:
                RESPUESTAS[nombre] = (datos, "application/json; charset=utf-8")
                ERRORES_DESCARGA.pop(nombre, None)


class Manejador(http.server.BaseHTTPRequestHandler):
    """Sirve public/ y los JSON en memoria con caché desactivada."""

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        print(f"[preview] {self.address_string()} {format % args}")

    def _enviar(self, codigo: int, cuerpo: bytes, content_type: str) -> None:
        self.send_response(codigo)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        self.send_header("Pragma", "no-cache")
        self.send_header("Expires", "0")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(cuerpo)

    def _servir_publico(self) -> None:
        ruta_url = self.path.split("?", 1)[0]
        nombre = ruta_url[len("/publico/"):]
        if nombre not in NOMBRES or "/" in nombre or ".." in nombre:
            self._enviar(404, b"Not found", "text/plain; charset=utf-8")
            return
        with LOCK:
            respuesta = RESPUESTAS.get(nombre)
            error = ERRORES_DESCARGA.get(nombre)
        if respuesta is None:
            detalle = error or "no disponible"
            cuerpo = f"No se pudo cargar {nombre}: {detalle}\n".encode("utf-8")
            self._enviar(502, cuerpo, "text/plain; charset=utf-8")
            return
        self._enviar(200, respuesta[0], respuesta[1])

    def _servir_estatico(self) -> None:
        ruta_pedida = self.path.split("?", 1)[0]
        if ruta_pedida == "/":
            ruta_archivo = PUBLICO / "index.html"
        else:
            relativa = ruta_pedida.lstrip("/")
            if relativa.startswith("publico/"):
                self._servir_publico()
                return
            ruta_archivo = (PUBLICO / relativa).resolve()
            try:
                ruta_archivo.relative_to(PUBLICO.resolve())
            except ValueError:
                self._enviar(403, b"Forbidden", "text/plain; charset=utf-8")
                return
        if not ruta_archivo.is_file():
            self._enviar(404, b"Not found", "text/plain; charset=utf-8")
            return
        tipos = {
            ".html": "text/html; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".js": "text/javascript; charset=utf-8",
            ".svg": "image/svg+xml",
            ".png": "image/png",
            ".json": "application/json; charset=utf-8",
            ".ico": "image/x-icon",
        }
        self._enviar(200, ruta_archivo.read_bytes(), tipos.get(ruta_archivo.suffix.lower(), "application/octet-stream"))

    def do_GET(self) -> None:  # noqa: N802
        if self.path.startswith("/publico/"):
            self._servir_publico()
        else:
            self._servir_estatico()

    def do_HEAD(self) -> None:  # noqa: N802
        self.do_GET()


def main() -> int:
    """Arranca la vista previa local."""
    parser = argparse.ArgumentParser(description="Vista previa local de CARRO_DATA_WEB_VE")
    parser.add_argument("--port", type=int, default=8000, help="Puerto local (por defecto 8000)")
    parser.add_argument("--fixture", type=Path, default=None, help="JSON o carpeta con datos de prueba")
    args = parser.parse_args()

    if not PUBLICO.is_dir():
        print(f"[preview] ERROR: no existe {PUBLICO}", file=sys.stderr)
        return 1

    if args.fixture is not None:
        preparar_fixture(args.fixture)
        origen = f"fixture local {args.fixture}"
    else:
        print("[preview] Descargando latest.json, history.json y health.json a memoria…")
        preparar_descarga()
        origen = URL_DATOS

    if all(RESPUESTAS.get(nombre) is None for nombre in NOMBRES):
        print("[preview] AVISO: no hay ningún JSON disponible; la página mostrará su estado de error.", file=sys.stderr)

    servidor = http.server.ThreadingHTTPServer(("127.0.0.1", args.port), Manejador)
    url = f"http://localhost:{args.port}"
    print(f"[preview] Datos: {origen}")
    for nombre in NOMBRES:
        if RESPUESTAS.get(nombre) is None:
            print(f"[preview] AVISO: {nombre} no disponible ({ERRORES_DESCARGA.get(nombre, 'error')})")
    print(f"[preview] Listo en {url} (Ctrl+C para parar)")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\n[preview] Servidor detenido.")
    finally:
        servidor.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
