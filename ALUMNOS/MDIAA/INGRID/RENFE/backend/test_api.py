"""
Tests de la Fase 5: endpoints de FastAPI contra la base de datos real.
Ejecutar con Docker Compose (desde RENFE/):
    docker compose run --rm backend python -m unittest -v
"""
from __future__ import annotations

import os
import unittest
from datetime import datetime, timedelta, timezone

import psycopg
from fastapi.testclient import TestClient

import main

client = TestClient(main.app)
NOW = datetime.now(timezone.utc)
OLD = NOW - timedelta(hours=2)          # posicion "antigua"

# Trenes de prueba (numeros 900xx que no existen en Renfe)
POSICIONES = [
    # vehicle_id, lat, lon, status, hora
    ("90101", 40.5000, -3.5000, "IN_TRANSIT_TO", NOW),
    ("90102", 40.5040, -3.4950, "IN_TRANSIT_TO", NOW),   # a ~600 m del 90101
    ("90103", 39.4660, -0.3770, "STOPPED_AT", OLD),      # posicion antigua
]


@unittest.skipUnless(os.getenv("DB_HOST"), "sin base de datos (DB_HOST no definida)")
class TestApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.conn = psycopg.connect(**main.DB_PARAMS, autocommit=True)
        cls.limpiar()
        with cls.conn.cursor() as cur:
            for vid, lat, lon, status, ts in POSICIONES:
                cur.execute("""INSERT INTO train_positions
                    (vehicle_id, trip_id, latitude, longitude, current_status,
                     position_timestamp, received_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                    (vid, f"{vid}12026-11-12", lat, lon, status, ts, ts))
            cur.execute("""INSERT INTO proximity_alerts
                (vehicle_id_1, vehicle_id_2, latitude_1, longitude_1, latitude_2,
                 longitude_2, distance_meters, threshold_meters, category,
                 direction_source, position_timestamp, captured_at)
                VALUES ('90101', '90102', 40.5, -3.5, 40.504, -3.495, 613.6, 1000,
                        'posible_alcance', 'rumbo', %s, %s)""", (NOW, NOW))

    @classmethod
    def tearDownClass(cls):
        cls.limpiar()
        cls.conn.close()

    @classmethod
    def limpiar(cls):
        with cls.conn.cursor() as cur:
            cur.execute("DELETE FROM proximity_alerts WHERE vehicle_id_1 LIKE '901__'")
            cur.execute("DELETE FROM train_positions WHERE vehicle_id LIKE '901__'")

    # --- /getAlertas -----------------------------------------------------------
    def test_alertas_ordenadas_y_con_limite(self):
        r = client.get("/getAlertas", params={"limit": 5})
        self.assertEqual(r.status_code, 200)
        alerts = r.json()["alerts"]
        self.assertLessEqual(len(alerts), 5)
        fechas = [a["captured_at"] for a in alerts]
        self.assertEqual(fechas, sorted(fechas, reverse=True))   # mas reciente primero

    def test_alertas_traen_lo_que_pide_el_enunciado(self):
        r = client.get("/getAlertas", params={"category": "posible_alcance", "limit": 500})
        alerta = next(a for a in r.json()["alerts"] if a["vehicle_id_1"] == "90101")
        for campo in ("vehicle_id_1", "vehicle_id_2", "distance_meters",
                      "threshold_meters", "captured_at"):
            self.assertIn(campo, alerta)

    def test_alertas_limite_invalido(self):
        self.assertEqual(client.get("/getAlertas", params={"limit": 0}).status_code, 422)

    # --- /getTren/{id} -----------------------------------------------------------
    def test_tren_existe(self):
        r = client.get("/getTren/90101")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["vehicle_id"], "90101")
        self.assertTrue(r.json()["is_recent"])

    def test_tren_no_existe_404(self):
        self.assertEqual(client.get("/getTren/00000").status_code, 404)

    # --- /getDistancia -------------------------------------------------------------
    def test_distancia_entre_dos_trenes(self):
        r = client.get("/getDistancia/90101/90102")
        self.assertEqual(r.status_code, 200)
        self.assertAlmostEqual(r.json()["distance_meters"], 613.6, delta=1)
        self.assertTrue(r.json()["below_threshold"])

    def test_distancia_mismo_tren_400(self):
        self.assertEqual(client.get("/getDistancia/90101/90101").status_code, 400)

    def test_distancia_tren_inexistente_404(self):
        self.assertEqual(client.get("/getDistancia/90101/00000").status_code, 404)

    def test_distancia_posicion_antigua_409(self):
        self.assertEqual(client.get("/getDistancia/90101/90103").status_code, 409)

    # --- /getTrenes y /health ------------------------------------------------------
    def test_trenes_recientes(self):
        ids = [t["vehicle_id"] for t in client.get("/getTrenes").json()["trains"]]
        self.assertIn("90101", ids)
        self.assertNotIn("90103", ids)          # la antigua no sale

    def test_health(self):
        r = client.get("/health")
        self.assertEqual(r.json()["status"], "ok")


class TestSinBaseDeDatos(unittest.TestCase):
    def test_bd_caida_devuelve_503(self):
        original = main.DB_PARAMS
        main.DB_PARAMS = {**original, "host": "127.0.0.1", "port": 1, "connect_timeout": 1}
        try:
            self.assertEqual(client.get("/getTren/90101").status_code, 503)
            self.assertEqual(client.get("/health").json()["status"], "degraded")
        finally:
            main.DB_PARAMS = original


if __name__ == "__main__":
    unittest.main()