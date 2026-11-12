"""
Tests de la Fase 3: guardado en PostgreSQL.
Solo se ejecutan si hay base de datos (DB_HOST definida); si no, se saltan.
Ejecutar con Docker Compose (desde RENFE/):
    docker compose run --rm collector python -m unittest -v
"""
from __future__ import annotations

import json
import logging
import os
import unittest
from dataclasses import replace
from datetime import datetime, timezone

import psycopg

from db import INSERT_ALERT, Store, alert_row
from renfe_collector import CollectorState, find_alerts, parse_positions, run_once

logging.disable(logging.CRITICAL)
NOW = datetime.now(timezone.utc)
DATA = os.path.join(os.path.dirname(__file__), "..", "data")
LECTURA_1 = os.path.join(DATA, "ejemplo_lectura_1.json")
LECTURA_2 = os.path.join(DATA, "ejemplo_lectura_2.json")


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


@unittest.skipUnless(os.getenv("DB_HOST"), "sin base de datos (DB_HOST no definida)")
class TestBaseDeDatos(unittest.TestCase):
    def setUp(self):
        self.store = Store.from_env()
        self.assertTrue(self.store.connect(attempts=5, delay=1))
        self.borrar_datos_de_ejemplo()

    def tearDown(self):
        self.borrar_datos_de_ejemplo()
        self.store.close()

    def borrar_datos_de_ejemplo(self):
        # Los trenes de ejemplo son 900xx: los quitamos para no mezclar con datos reales
        with self.store.conn.cursor() as cur:
            cur.execute("DELETE FROM proximity_alerts WHERE vehicle_id_1 LIKE '900__'")
            cur.execute("DELETE FROM train_positions WHERE vehicle_id LIKE '900__'")

    def contar(self, tabla):
        with self.store.conn.cursor() as cur:
            cur.execute(f"SELECT count(*) FROM {tabla} WHERE "
                        + ("vehicle_id" if tabla == "train_positions" else "vehicle_id_1")
                        + " LIKE '900__'")
            return cur.fetchone()[0]

    def test_guarda_posiciones_y_alertas(self):
        state = CollectorState()
        run_once(state, LECTURA_1, self.store)
        run_once(state, LECTURA_2, self.store)
        self.assertEqual(self.contar("train_positions"), 16)   # 8 trenes x 2 lecturas
        self.assertEqual(self.contar("proximity_alerts"), 8)   # 4 alertas x 2 lecturas

    def test_no_duplica_si_se_lee_lo_mismo_otra_vez(self):
        run_once(CollectorState(), LECTURA_1, self.store)
        # Un colector "nuevo" (como tras un reinicio) vuelve a leer lo mismo
        positions = parse_positions(load(LECTURA_1), NOW)
        alerts = find_alerts(positions, 1000, NOW)
        self.assertEqual(self.store.save(positions, alerts), (0, 0))

    def test_la_bd_rechaza_alertas_que_incumplen_el_umbral(self):
        positions = parse_positions(load(LECTURA_1), NOW)
        alerta = find_alerts(positions, 1000, NOW)[0]
        mala = replace(alerta, distance_meters=2000.0)          # 2000 m no es < 1000 m
        with self.assertRaises(psycopg.errors.CheckViolation):
            with self.store.conn.cursor() as cur:
                cur.execute(INSERT_ALERT, alert_row(mala))


if __name__ == "__main__":
    unittest.main()