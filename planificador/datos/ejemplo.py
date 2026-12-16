# -*- coding: utf-8 -*-
"""Datos de ejemplo de un taller ficticio de mochilas y bolsos (todo inventado: artículos, clientes, cantidades).

    escribe_ejemplo(carpeta)  ->  articulos, ordenes, rutas, materiales, stock, pedidos y secuencias (lo que daría el
                                  ERP) y el catálogo de fabricación (catalogo_articulos, catalogo_rutas,
                                  catalogo_materiales) para dar de alta órdenes nuevas.

Nunca toca datos/ordenes_nuevas.csv: las órdenes que se den de alta sobreviven a regenerar el ejemplo.
"""
from __future__ import annotations

import datetime
import pathlib
import random

from .tablas import escribe_csv

# ------------------------------------------------------------------ artículos
# codigo: (descripción, stock de producto terminado, pedidos de venta pendientes, consumo medio mensual, clase)
ARTICULOS = {
    "MO-20":   ("Mochila urbana 20 L",          420, 380, 310, "A"),
    "MO-30":   ("Mochila de viaje 30 L",        150, 260, 180, "A"),
    "BA-TOTE": ("Bolsa tote de lona",           900, 200, 260, "B"),
    "RI-01":   ("Riñonera de nailon",           640,   0,  90, "C"),
    "NE-01":   ("Neceser acolchado",            210, 120, 140, "B"),
    "CA-PIEL": ("Cartera de piel encerada",      80,  60,  70, "B"),
    "MO-KIDS": ("Mochila infantil",            1500,   0,  40, "C"),
    "BO-CORP": ("Bolsa de regalo para empresa",   0,   0,   0, "bajo pedido"),
}

# ------------------------------------------------------------------ rutas por artículo: (recurso, operación, horas por cada 100 uds)
RUTAS = {
    "SE-PANEL20": [("LASER", "corte láser de paneles 20 L", 0.7)],
    "SE-PANEL30": [("LASER", "corte láser de paneles 30 L", 0.9)],
    "SE-CORREA":  [("COST", "cortar cinta de correa", 0.5), ("COST", "coser acolchado de correa", 1.4)],
    "SE-SOLAPA":  [("SCT", "SERIGRAFIA solapa en subcontrata", 1.0)],
    "MO-20":   [("MONT", "coser cuerpo de mochila", 2.6), ("MONT", "poner correas", 1.2), ("REMACH", "remachar refuerzos", 0.8),
                ("BORD", "bordar logo", 1.0), ("EMBALAJE", "embolsar mochila", 0.5), ("EMBALAJE", "precintar caja", 0.4)],
    "MO-30":   [("MONT", "coser cuerpo de mochila", 3.2), ("MONT", "poner correas", 1.3), ("REMACH", "remachar refuerzos", 0.9),
                ("EMBALAJE", "embolsar mochila", 0.6), ("EMBALAJE", "precintar caja", 0.4)],
    "BA-TOTE": [("TINTE", "teñir lona", 0.9), ("COST", "coser asas", 0.7), ("EMBALAJE", "embolsar bolsa", 0.3)],
    "RI-01":   [("COST", "coser cremallera", 0.8), ("COST", "coser cinturón", 0.6), ("EMBALAJE", "embolsar riñonera", 0.3)],
    "NE-01":   [("COST", "coser forro", 0.9), ("MONT", "montar neceser", 1.0), ("EMBALAJE", "embolsar neceser", 0.3)],
    "CA-PIEL": [("LASER", "corte láser de piel", 1.0), ("TINTE", "encerar piel", 2.0), ("COST", "coser cartera", 3.0),
                ("EMBALAJE", "precintar caja", 0.4)],
    "MO-KIDS": [("MONT", "coser cuerpo de mochila", 2.0), ("BORD", "bordar dibujo", 1.2), ("EMBALAJE", "embolsar mochila", 0.4)],
    "BO-CORP": [("COST", "coser asas", 0.8), ("BORD", "bordar logo del cliente", 0.6), ("EMBALAJE", "embolsar bolsa", 0.3)],
}
DESC_SEMI = {"SE-PANEL20": "Paneles cortados 20 L", "SE-PANEL30": "Paneles cortados 30 L",
             "SE-CORREA": "Correa acolchada", "SE-SOLAPA": "Solapa serigrafiada"}
# lista de materiales por unidad: (artículo, descripción, cantidad por ud)
MATERIALES = {
    "SE-PANEL20": [("MP-LONA", "Lona encerada (m)", 0.6)],
    "SE-PANEL30": [("MP-LONA", "Lona encerada (m)", 0.8)],
    "SE-CORREA":  [("MP-CINTA", "Cinta de nailon 40 mm (m)", 1.2), ("MP-ESPUMA", "Espuma de 8 mm (m)", 0.3)],
    "SE-SOLAPA":  [("MP-LONA", "Lona encerada (m)", 0.1)],
    "MO-20":   [("SE-PANEL20", DESC_SEMI["SE-PANEL20"], 1), ("SE-CORREA", DESC_SEMI["SE-CORREA"], 2),
                ("MP-CREM", "Cremallera 50 cm", 1), ("MP-HEB", "Hebilla de 40 mm", 2)],
    "MO-30":   [("SE-PANEL30", DESC_SEMI["SE-PANEL30"], 1), ("SE-CORREA", DESC_SEMI["SE-CORREA"], 2),
                ("SE-SOLAPA", DESC_SEMI["SE-SOLAPA"], 1), ("MP-CREM", "Cremallera 50 cm", 2), ("MP-HEB", "Hebilla de 40 mm", 2)],
    "BA-TOTE": [("MP-LONA", "Lona encerada (m)", 0.5), ("MP-CINTA", "Cinta de nailon 40 mm (m)", 1.0)],
    "RI-01":   [("MP-NAILON", "Nailon ripstop (m)", 0.3), ("MP-CREM", "Cremallera 50 cm", 1), ("MP-HEB", "Hebilla de 40 mm", 1)],
    "NE-01":   [("MP-NAILON", "Nailon ripstop (m)", 0.4), ("MP-ESPUMA", "Espuma de 8 mm (m)", 0.2), ("MP-CREM", "Cremallera 50 cm", 1)],
    "CA-PIEL": [("MP-PIEL", "Piel vacuno (dm²)", 4)],
    "MO-KIDS": [("MP-NAILON", "Nailon ripstop (m)", 0.5), ("MP-CREM", "Cremallera 50 cm", 1)],
    "BO-CORP": [("MP-LONA", "Lona encerada (m)", 0.4), ("MP-CINTA", "Cinta de nailon 40 mm (m)", 1.0)],
}
# stock de materia prima y semielaborados: TALLER, SUB1 (material ya en la subcontrata), en camino
STOCK = {
    # casi todo alcanza; la espuma depende de lo que está en camino y el nailon no llega para todas las órdenes
    "MP-LONA": (1800, 60, 400), "MP-CINTA": (5000, 0, 0), "MP-ESPUMA": (650, 0, 300), "MP-CREM": (4000, 0, 600),
    "MP-HEB": (3900, 0, 0), "MP-NAILON": (520, 0, 0), "MP-PIEL": (1600, 0, 1000),
    "SE-PANEL20": (150, 0, 0), "SE-PANEL30": (0, 0, 0), "SE-CORREA": (300, 0, 0), "SE-SOLAPA": (0, 0, 0),
}
# órdenes: (artículo, cantidad, cliente, días hasta la entrega de la orden)
ORDENES = [
    ("SE-PANEL20", 600, "Almacén", 6), ("SE-PANEL20", 400, "Almacén", 15), ("SE-PANEL30", 500, "Almacén", 8),
    ("SE-CORREA", 900, "Almacén", 5), ("SE-CORREA", 1000, "Almacén", 14), ("SE-SOLAPA", 500, "Almacén", 9),
    ("MO-20", 250, "Almacén", 10), ("MO-20", 250, "Almacén", 12), ("MO-20", 250, "Almacén", 20), ("MO-20", 250, "Almacén", 24),
    ("MO-30", 250, "Almacén", 12), ("MO-30", 250, "Almacén", 16),
    ("BA-TOTE", 800, "Almacén", 18), ("RI-01", 400, "Almacén", 30), ("NE-01", 450, "Almacén", 12),
    ("CA-PIEL", 200, "Almacén", 9), ("CA-PIEL", 150, "Almacén", 25), ("MO-KIDS", 300, "Almacén", 40), ("RI-01", 300, "Almacén", 35), ("NE-01", 300, "Almacén", 28),
    ("SE-CORREA", 600, "Almacén", 22),
    ("BO-CORP", 200, "Regalos Corporativos Demo", 15),
]
# pedidos de cliente pendientes: (artículo, cliente, días hasta la entrega, unidades)
PEDIDOS = [
    ("MO-20", "Deportes Ejemplo", 4, 300), ("MO-20", "Montaña Ficticia", 9, 250), ("MO-30", "Viajes Demo", 9, 200),
    ("MO-30", "Deportes Ejemplo", 15, 140), ("NE-01", "Farmacias Muestra", 5, 120), ("BA-TOTE", "Librerías Prueba", 11, 900),
    ("CA-PIEL", "Regalos Muestra", 10, 110),
]

HOY = datetime.date(2026, 3, 2)


def escribe_ejemplo(carpeta: pathlib.Path) -> list:
    carpeta = pathlib.Path(carpeta)
    rnd = random.Random(42)
    iso = lambda d: (HOY + datetime.timedelta(days=d)).isoformat()
    ddmm = lambda d: (HOY + datetime.timedelta(days=d)).strftime("%d/%m/%Y")
    escritos = []

    def escribe(nombre, cab, filas):
        escribe_csv(carpeta / nombre, cab, filas, crlf=True)
        escritos.append(nombre)

    # necesidad de los próximos 3 meses (0 = la proyección no pide nada): consumo menos stock libre
    filas = []
    for a, (d, st, pv, cm, cl) in ARTICULOS.items():
        nec = max(0, round(cm * 3 + pv - st))
        filas.append([a, d, st, pv, cm, cl, nec])
    escribe("articulos.csv", ["codigo", "descripcion", "stock", "pedidos_venta", "consumo_mensual", "clase", "necesidad_3_meses"], filas)

    ords, rutas, mats = [], [], []
    for n, (a, q, cli, ent) in enumerate(ORDENES, start=1):
        ped = f"P{n:03d}"; desc = ARTICULOS.get(a, (DESC_SEMI.get(a),))[0]
        ords.append([ped, f"OT-{1000 + n}", a, desc, q, "ud", cli, ddmm(-rnd.randint(3, 20)), ddmm(ent)])
        for k, (rec, op, h100) in enumerate(RUTAS[a], start=1):
            rutas.append([ped, k * 10, rec, op, round(h100 * q / 100, 2)])
        for k, (m, md, c) in enumerate(MATERIALES[a], start=1):
            mats.append([ped, k, m, md, round(c * q, 2), "ud"])
    escribe("ordenes.csv", ["pedido", "ot", "articulo", "descripcion", "cantidad", "ud", "cliente", "fecha", "entrega"], ords)
    escribe("rutas.csv", ["pedido", "posicion", "recurso", "operacion", "horas"], rutas)
    escribe("materiales.csv", ["pedido", "posicion", "articulo", "descripcion", "cantidad", "ud"], mats)

    filas = [[a, "", tal, sub, 0, cam] for a, (tal, sub, cam) in STOCK.items()]
    filas += [[a, d, 0, 0, st, 0] for a, (d, st, *_r) in ARTICULOS.items()]
    escribe("stock.csv", ["articulo", "descripcion", "TALLER", "SUB1", "PT", "en_camino"], filas)
    escribe("pedidos.csv", ["pedido", "cliente", "articulo", "fecha_entrega", "pendiente"],
            [[f"V{500 + i}", c, a, iso(d), u] for i, (a, c, d, u) in enumerate(PEDIDOS, start=1)])
    escribe("secuencias.csv", ["articulo", "paso", "operacion", "estado"],
            [[a, k, op, "confirmada"] for a, ruta in RUTAS.items() if len(ruta) > 1 for k, (_, op, _) in enumerate(ruta, start=1)])

    # catálogo de fabricación: lo que se puede fabricar, con su ruta y sus materiales estándar
    escribe("catalogo_articulos.csv", ["articulo", "descripcion", "ud"],
            [[a, ARTICULOS.get(a, (DESC_SEMI.get(a),))[0], "ud"] for a in RUTAS])
    escribe("catalogo_rutas.csv", ["articulo", "posicion", "recurso", "operacion", "horas_por_100"],
            [[a, k * 10, rec, op, h] for a, ruta in RUTAS.items() for k, (rec, op, h) in enumerate(ruta, start=1)])
    escribe("catalogo_materiales.csv", ["articulo", "posicion", "material", "descripcion", "cantidad_por_ud", "ud"],
            [[a, k, m, md, c, "ud"] for a, ls in MATERIALES.items() for k, (m, md, c) in enumerate(ls, start=1)])
    return escritos
