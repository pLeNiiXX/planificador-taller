# -*- coding: utf-8 -*-
"""Línea de órdenes del planificador.

    python3 -m planificador planifica [--optimista] [--intentos N] [--semilla N] [--procesos N] [--max-dias N] [--sin-web]
    python3 -m planificador valida [--optimista] [--json]
    python3 -m planificador web                    vuelve a hacer la web y los CSV desde el último plan
    python3 -m planificador servidor [--puerto N]  web + formulario de órdenes nuevas en http://127.0.0.1:N/
    python3 -m planificador orden alta ARTICULO CANTIDAD [--cliente X] [--entrega dd/mm/aaaa]
    python3 -m planificador orden importa HOJA.csv|HOJA.xlsx
    python3 -m planificador orden lista
    python3 -m planificador orden baja N001
    python3 -m planificador catalogo
    python3 -m planificador ejemplo                regenera los datos de ejemplo (no toca las órdenes nuevas)
Opción común: --raiz CARPETA (por defecto, la del proyecto). Entorno: PLAN_INTENTOS, PLAN_SEMILLA, PLAN_PROCESOS.

Códigos de salida: 0 bien · 1 el plan no pasa la revisión · 2 datos o configuración con problemas · 3 no encontrado.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys

from .errores import ErrorConProblemas, NoEncontrado, PlanificadorError
from .motor import Opciones
from .servicio import Planificador


def _entero_env(nombre):
    v = os.environ.get(nombre)
    return int(v) if v else None


def _argumentos(argv):
    ap = argparse.ArgumentParser(prog="python3 -m planificador", description="Planificador de taller")
    ap.add_argument("--raiz", help="carpeta del proyecto (config/, datos/, salida/)")
    sub = ap.add_subparsers(dest="orden", required=True)

    p = sub.add_parser("planifica", help="calcula el plan, lo revisa y hace la web y los CSV")
    p.add_argument("--optimista", action="store_true", help="contar el material en camino como disponible")
    p.add_argument("--intentos", type=int); p.add_argument("--semilla", type=int)
    p.add_argument("--procesos", type=int); p.add_argument("--max-dias", type=int)
    p.add_argument("--sin-web", action="store_true", help="solo plan.json")

    p = sub.add_parser("valida", help="revisa el último plan guardado")
    p.add_argument("--optimista", action="store_true"); p.add_argument("--json", action="store_true")

    sub.add_parser("web", help="vuelve a hacer la web y los CSV desde el último plan")
    p = sub.add_parser("servidor", help="web y órdenes nuevas en el navegador")
    p.add_argument("--puerto", type=int, default=8765)
    sub.add_parser("catalogo", help="artículos que se pueden fabricar")
    sub.add_parser("ejemplo", help="regenera los datos de ejemplo")

    p = sub.add_parser("orden", help="órdenes nuevas")
    so = p.add_subparsers(dest="accion", required=True)
    a = so.add_parser("alta"); a.add_argument("articulo"); a.add_argument("cantidad")
    a.add_argument("--cliente", default=""); a.add_argument("--entrega", default="")
    i = so.add_parser("importa"); i.add_argument("hoja")
    so.add_parser("lista")
    b = so.add_parser("baja"); b.add_argument("pedido")
    return ap.parse_args(argv)


def main(argv=None) -> int:
    args = _argumentos(sys.argv[1:] if argv is None else argv)
    srv = Planificador(args.raiz)
    try:
        if args.orden == "planifica":
            op = Opciones(optimista=args.optimista,
                          intentos=args.intentos or _entero_env("PLAN_INTENTOS"),
                          semilla=args.semilla if args.semilla is not None else _entero_env("PLAN_SEMILLA"),
                          procesos=args.procesos or _entero_env("PLAN_PROCESOS"), max_dias=args.max_dias)
            r = srv.replanifica(op, web=not args.sin_web)
            print(r.resumen); print(); print(r.texto_validacion); print()
            print("escrito:", *[str(p.relative_to(srv.rutas.raiz)) for p in r.archivos], f"({r.segundos:.1f} s)")
            return 0 if r.validacion["reglas_ok"] else 1
        if args.orden == "valida":
            v = srv.valida_guardado(args.optimista)
            from .validacion import texto
            print(json.dumps(v.res, ensure_ascii=False, indent=1) if args.json else texto(v))
            return 0 if v.ok else 1
        if args.orden == "web":
            print("escrito:", *[str(p.relative_to(srv.rutas.raiz)) for p in srv.web()])
            return 0
        if args.orden == "servidor":
            from .servidor import sirve
            sirve(srv, args.puerto)
            return 0
        if args.orden == "catalogo":
            for a in srv.catalogo():
                print(f'{a["codigo"]:<12} {a["descripcion"]:<34} {a["horas_por_100"]:>5.2f} h/100 · ' +
                      " → ".join(p["recurso"] for p in a["ruta"]))
            return 0
        if args.orden == "ejemplo":
            print("escrito en datos/:", ", ".join(srv.ejemplo()))
            return 0
        if args.orden == "orden":
            if args.accion == "alta":
                o = srv.alta({"articulo": args.articulo, "cantidad": args.cantidad, "cliente": args.cliente,
                              "entrega": args.entrega}, origen="línea de órdenes")
                print(f'orden nueva {o["pedido"]}: {o["cantidad"]:g} × {o["articulo"]} para {o["cliente"]}, '
                      f'entrega {o["entrega"]}. Para meterla en el plan: python3 -m planificador planifica')
            elif args.accion == "importa":
                ruta = pathlib.Path(args.hoja)
                if not ruta.exists():
                    raise NoEncontrado(f"no existe {ruta}")
                os_ = srv.importa(ruta.read_bytes(), ruta.name)
                print(f"{len(os_)} órdenes nuevas: " + ", ".join(o["pedido"] for o in os_))
            elif args.accion == "lista":
                ls = srv.ordenes_nuevas()
                if not ls:
                    print("no hay órdenes nuevas")
                for o in ls:
                    print(f'{o["pedido"]}  {o["articulo"]:<12} {o["cantidad"]:>7g}  {o["cliente"]:<28} entrega {o["entrega"]}  '
                          f'({o["horas"]} h teóricas, {o["origen"]})')
            elif args.accion == "baja":
                o = srv.baja(args.pedido)
                print(f'quitada la orden nueva {o["pedido"]} ({o["articulo"]})')
            return 0
    except ErrorConProblemas as e:
        print(e.texto(), file=sys.stderr); return 2
    except NoEncontrado as e:
        print(str(e), file=sys.stderr); return 3
    except PlanificadorError as e:
        print(str(e), file=sys.stderr); return 2
    return 0
