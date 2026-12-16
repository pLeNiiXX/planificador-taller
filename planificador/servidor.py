# -*- coding: utf-8 -*-
"""Servidor local: sirve la web del planning y una API JSON para dar de alta órdenes nuevas y replanificar.

    python3 -m planificador servidor [--puerto 8765]

Solo escucha en 127.0.0.1 (no es accesible desde otros equipos) y está pensado para una persona o un equipo pequeño
en el mismo ordenador. Protecciones:
  - la cabecera Host tiene que ser localhost o 127.0.0.1 (evita que una web ajena llegue por DNS rebinding)
  - las peticiones que cambian algo necesitan la cabecera X-Planificador (una web ajena no puede ponerla sin permiso)
  - cuerpo de 5 MB como mucho

API (todas responden JSON; los errores, {"error": texto, "problemas": [{mensaje, origen, fila, campo}]}):
  GET    /api/estado                        plan actual y si hay órdenes nuevas sin planificar
  GET    /api/catalogo                      artículos que se pueden fabricar
  GET    /api/ordenes-nuevas                órdenes dadas de alta
  GET    /api/ordenes-nuevas/plantilla.csv  hoja de ejemplo para importar
  POST   /api/ordenes-nuevas                {articulo, cantidad, cliente?, entrega?}  -> 201
  POST   /api/ordenes-nuevas/importar       cuerpo: el archivo (CSV o .xlsx); cabecera X-Nombre-Archivo -> 201
  DELETE /api/ordenes-nuevas/<pedido>       quita una orden nueva
  POST   /api/replanificar                  vuelve a calcular el plan y la web
Códigos: 400 petición mal hecha · 403 origen no permitido · 404 no existe · 413 demasiado grande ·
         422 datos con problemas · 500 fallo interno (el detalle va a la consola, no a la respuesta).
"""
from __future__ import annotations

import http.server
import json
import logging
import pathlib
import re
import traceback
import urllib.parse

from .errores import ErrorConProblemas, NoEncontrado, PlanificadorError
from .servicio import Planificador

CUERPO_MAXIMO = 5 * 1024 * 1024
HOSTS = {"localhost", "127.0.0.1", "[::1]"}
log = logging.getLogger("planificador.servidor")


class _Error(Exception):
    def __init__(self, codigo: int, mensaje: str):
        super().__init__(mensaje)
        self.codigo, self.mensaje = codigo, mensaje


def crea_manejador(srv: Planificador):
    class Manejador(http.server.BaseHTTPRequestHandler):
        server_version = "Planificador/2"
        protocol_version = "HTTP/1.0"          # cada respuesta cierra la conexión: más simple y sin hilos colgados
        timeout = 30

        # ---------------------------------------------------- utilidades
        def log_message(self, fmt, *args):
            log.info("%s %s", self.address_string(), fmt % args)

        def _envia(self, codigo: int, cuerpo: bytes, tipo: str, extra: dict = None):
            self.send_response(codigo)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(cuerpo)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(cuerpo)

        def _json(self, codigo: int, datos):
            self._envia(codigo, json.dumps(datos, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def _host_valido(self) -> bool:
            host = (self.headers.get("Host") or "").strip().lower()
            nombre = host.rsplit(":", 1)[0] if not host.startswith("[") else host.split("]")[0] + "]"
            return nombre in HOSTS

        def _cuerpo(self) -> bytes:
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                raise _Error(400, "Content-Length no es un número")
            if n > CUERPO_MAXIMO:
                raise _Error(413, f"el cuerpo pasa de {CUERPO_MAXIMO // (1024 * 1024)} MB")
            return self.rfile.read(n) if n else b""

        def _cuerpo_json(self) -> dict:
            crudo = self._cuerpo()
            try:
                datos = json.loads(crudo.decode("utf-8") or "{}")
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise _Error(400, "el cuerpo no es JSON válido")
            if not isinstance(datos, dict):
                raise _Error(400, "se esperaba un objeto JSON")
            return datos

        def _atiende(self, metodo: str):
            ruta = urllib.parse.urlsplit(self.path).path.rstrip("/") or "/"
            try:
                if not self._host_valido():
                    raise _Error(403, "solo se admiten peticiones a localhost")
                if metodo in ("POST", "DELETE") and self.headers.get("X-Planificador") != "1":
                    raise _Error(403, "falta la cabecera X-Planificador")
                self._despacha(metodo, ruta)
            except _Error as e:
                if metodo in ("POST", "DELETE"):
                    self.close_connection = True       # el cuerpo puede no haberse leído
                self._json(e.codigo, {"error": e.mensaje})
            except ErrorConProblemas as e:
                self._json(422, {"error": e.titulo, "problemas": [p.a_dict() for p in e.problemas]})
            except NoEncontrado as e:
                self._json(404, {"error": str(e)})
            except PlanificadorError as e:
                self._json(422, {"error": str(e)})
            except Exception:                           # noqa: BLE001 — el servidor no se cae por una petición
                log.error("fallo atendiendo %s %s\n%s", metodo, ruta, traceback.format_exc())
                self._json(500, {"error": "fallo interno del planificador; el detalle está en la consola"})

        # ---------------------------------------------------- rutas
        def _despacha(self, metodo: str, ruta: str):
            if metodo in ("GET", "HEAD"):
                if ruta in ("/", "/index.html", "/planning.html"):
                    return self._pagina()
                if ruta == "/api/estado":
                    return self._json(200, self._estado())
                if ruta == "/api/catalogo":
                    return self._json(200, {"articulos": srv.catalogo()})
                if ruta == "/api/ordenes-nuevas":
                    return self._json(200, {"ordenes": srv.ordenes_nuevas()})
                if ruta == "/api/ordenes-nuevas/plantilla.csv":
                    return self._envia(200, srv.plantilla(), "text/csv; charset=utf-8",
                                       {"Content-Disposition": 'attachment; filename="ordenes_nuevas_plantilla.csv"'})
                raise _Error(404, "no existe")
            if metodo == "POST":
                if ruta == "/api/ordenes-nuevas":
                    return self._json(201, {"orden": srv.alta(self._cuerpo_json())})
                if ruta == "/api/ordenes-nuevas/importar":
                    nombre = urllib.parse.unquote(self.headers.get("X-Nombre-Archivo") or "hoja.csv")
                    nombre = pathlib.PurePath(nombre).name[:120] or "hoja.csv"
                    return self._json(201, {"ordenes": srv.importa(self._cuerpo(), nombre)})
                if ruta == "/api/replanificar":
                    self._cuerpo()
                    return self._json(200, srv.replanifica().a_dict())
                raise _Error(404, "no existe")
            if metodo == "DELETE":
                m = re.fullmatch(r"/api/ordenes-nuevas/([A-Za-z0-9_-]{1,40})", ruta)
                if m:
                    return self._json(200, {"orden": srv.baja(m.group(1))})
                raise _Error(404, "no existe")
            raise _Error(405, "método no admitido")

        def _pagina(self):
            html = srv.rutas.salida / "planning.html"
            if not html.exists():
                srv.replanifica()
            self._envia(200, html.read_bytes(), "text/html; charset=utf-8",
                        {"Content-Security-Policy": "default-src 'self'; script-src 'unsafe-inline'; "
                                                    "style-src 'unsafe-inline' https://fonts.googleapis.com; "
                                                    "font-src https://fonts.gstatic.com; img-src 'self' data:; "
                                                    "connect-src 'self'; frame-ancestors 'none'"})

        def _estado(self) -> dict:
            plan, nuevas = srv.rutas.plan(False), srv.rutas.ordenes_nuevas
            t_plan = plan.stat().st_mtime if plan.exists() else None
            t_nuevas = nuevas.stat().st_mtime if nuevas.exists() else None
            return {"hay_plan": t_plan is not None,
                    "pendiente": bool(t_nuevas and (t_plan is None or t_nuevas > t_plan)),
                    "ordenes_nuevas": len(srv.ordenes_nuevas())}

        def do_GET(self): self._atiende("GET")
        def do_HEAD(self): self._atiende("HEAD")
        def do_POST(self): self._atiende("POST")
        def do_DELETE(self): self._atiende("DELETE")
        def do_PUT(self): self._atiende("PUT")
        def do_PATCH(self): self._atiende("PATCH")

    return Manejador


class _Servidor(http.server.ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 32


def crea_servidor(srv: Planificador, puerto: int = 8765) -> http.server.HTTPServer:
    """Un hilo por petición (el navegador pide varias cosas a la vez). Lo que escribe o planifica pasa por el
       cerrojo del servicio: una operación a la vez. Los procesos de la búsqueda (fork) solo calculan."""
    return _Servidor(("127.0.0.1", puerto), crea_manejador(srv))


def sirve(srv: Planificador, puerto: int = 8765):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    httpd = crea_servidor(srv, puerto)
    print(f"Planificador en http://127.0.0.1:{httpd.server_address[1]}/  (Ctrl+C para parar)", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
