"""Servicio HTTP: panel web (Cliente 2) y API JSON de consulta.

HTTP es un protocolo de capa de aplicación que viaja sobre TCP.

Rutas:
  GET /                      Panel web
  GET /static/<archivo>      CSS y JavaScript del panel
  GET /api/estado            Estado de cada sensor (valor, umbral, alarma, estadísticas UDP)
  GET /api/mediciones?n=50   Últimas mediciones (opcional: &sensor_id=...)
  GET /api/alarmas?n=100     Historial de alarmas (opcional: &sensor_id=...)
"""

import json
import logging
import mimetypes
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

log = logging.getLogger("HTTP")

DIRECTORIO_STATIC = (Path(__file__).parent / "static").resolve()


def _entero(valor, por_defecto, minimo=1, maximo=500):
    try:
        return max(minimo, min(maximo, int(valor)))
    except (TypeError, ValueError):
        return por_defecto


def crear_handler(store):
    class Handler(BaseHTTPRequestHandler):
        server_version = "IoTServer/1.0"

        def do_GET(self):
            url = urlparse(self.path)
            query = parse_qs(url.query)
            sensor_id = query.get("sensor_id", [None])[0]

            if url.path in ("/", "/index.html"):
                self._archivo(DIRECTORIO_STATIC / "index.html")
            elif url.path.startswith("/static/"):
                self._archivo(DIRECTORIO_STATIC / url.path[len("/static/"):])
            elif url.path == "/api/estado":
                self._json(store.estado())
            elif url.path == "/api/mediciones":
                n = _entero(query.get("n", [50])[0], 50)
                self._json(store.mediciones(n, sensor_id))
            elif url.path == "/api/alarmas":
                n = _entero(query.get("n", [100])[0], 100)
                self._json(store.alarmas(n, sensor_id))
            else:
                self._json({"error": "No encontrado"}, 404)

        def _json(self, datos, codigo=200):
            cuerpo = json.dumps(datos, ensure_ascii=False).encode("utf-8")
            self.send_response(codigo)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(cuerpo)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(cuerpo)

        def _archivo(self, ruta: Path):
            ruta = ruta.resolve()
            # Impide salir de la carpeta static (p. ej. /static/../server.py).
            if DIRECTORIO_STATIC not in ruta.parents or not ruta.is_file():
                self._json({"error": "No encontrado"}, 404)
                return
            cuerpo = ruta.read_bytes()
            tipo = mimetypes.guess_type(ruta.name)[0] or "application/octet-stream"
            if tipo.startswith("text/") or tipo == "application/javascript":
                tipo += "; charset=utf-8"
            self.send_response(200)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(cuerpo)))
            self.end_headers()
            self.wfile.write(cuerpo)

        def log_message(self, formato, *args):
            # Las consultas periódicas del panel generan mucho ruido: nivel DEBUG.
            log.debug("%s - %s", self.client_address[0], formato % args)

    return Handler


class HTTPService(threading.Thread):
    def __init__(self, store, host: str, puerto: int):
        super().__init__(name="http-server", daemon=True)
        self.httpd = ThreadingHTTPServer((host, puerto), crear_handler(store))
        self.httpd.daemon_threads = True
        self.direccion = self.httpd.server_address

    def run(self):
        log.info("Panel web en http://%s:%d/", *self.direccion[:2])
        self.httpd.serve_forever()

    def cerrar(self):
        self.httpd.shutdown()
        self.httpd.server_close()
