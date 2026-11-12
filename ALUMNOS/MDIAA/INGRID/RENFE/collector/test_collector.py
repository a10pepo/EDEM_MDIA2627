"""
Tests de la Fase 1: cada test comprueba un requisito del enunciado
o una de nuestras hipotesis.
Ejecutar desde la carpeta collector/:   python3 -m unittest -v
"""
from __future__ import annotations

import json
import logging
import os
import unittest
from dataclasses import replace
from datetime import datetime, timezone

from renfe_collector import (
    CollectorState, angle_difference, are_consecutive, bearing_degrees,
    find_alerts, haversine_meters, parity, parse_positions, run_once,
    valid_coordinates,
)

logging.disable(logging.CRITICAL)        # que los tests no llenen la pantalla
NOW = datetime.now(timezone.utc)
DATA = os.path.join(os.path.dirname(__file__), "..", "data")
LECTURA_1 = os.path.join(DATA, "ejemplo_lectura_1.json")
LECTURA_2 = os.path.join(DATA, "ejemplo_lectura_2.json")


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


class TestGeometria(unittest.TestCase):
    def test_haversine_madrid_barcelona(self):
        # Atocha -> Sants: unos 502 km en linea recta
        d = haversine_meters(40.4065, -3.6895, 41.3793, 2.1404)
        self.assertAlmostEqual(d / 1000, 502, delta=2)

    def test_haversine_mismo_punto(self):
        self.assertEqual(haversine_meters(40.0, -3.0, 40.0, -3.0), 0.0)

    def test_rumbo_puntos_cardinales(self):
        self.assertAlmostEqual(bearing_degrees(40, -3, 41, -3), 0, delta=0.1)    # norte
        self.assertAlmostEqual(bearing_degrees(40, -3, 39, -3), 180, delta=0.1)  # sur
        self.assertAlmostEqual(bearing_degrees(0, 0, 0, 1), 90, delta=0.1)       # este

    def test_diferencia_de_angulos(self):
        self.assertEqual(angle_difference(350, 10), 20)
        self.assertEqual(angle_difference(0, 180), 180)


class TestValidacion(unittest.TestCase):
    def test_coordenadas(self):
        self.assertTrue(valid_coordinates(40.4, -3.7))
        self.assertFalse(valid_coordinates(123, -3.7))     # latitud imposible
        self.assertFalse(valid_coordinates(0, 0))          # GPS sin senal
        self.assertFalse(valid_coordinates(None, -3.7))    # campo ausente
        self.assertFalse(valid_coordinates("abc", -3.7))   # no es un numero

    def test_parseo_descarta_invalidos_y_duplicados(self):
        positions = parse_positions(load(LECTURA_1), NOW)
        # 12 entidades: 1 duplicada + 3 invalidas -> 8 trenes
        self.assertEqual(len(positions), 8)
        self.assertEqual(len({p.vehicle_id for p in positions}), 8)

    def test_feed_vacio(self):
        self.assertEqual(parse_positions({}, NOW), [])
        self.assertEqual(parse_positions({"entity": []}, NOW), [])

    def test_hora_de_la_cabecera(self):
        positions = parse_positions(load(LECTURA_1), NOW)
        esperado = datetime.fromtimestamp(1794494870, tz=timezone.utc)
        self.assertTrue(all(p.position_timestamp == esperado for p in positions))


class TestReglasDeAlerta(unittest.TestCase):
    def setUp(self):
        self.positions = parse_positions(load(LECTURA_1), NOW)

    def test_cada_pareja_una_vez_y_nunca_consigo_mismo(self):
        alerts = find_alerts(self.positions, 10_000_000, NOW)   # umbral enorme
        n = len(self.positions)
        self.assertEqual(len(alerts), n * (n - 1) // 2)
        parejas = {frozenset((a.vehicle_id_1, a.vehicle_id_2)) for a in alerts}
        self.assertEqual(len(parejas), len(alerts))              # sin repetidas
        self.assertTrue(all(a.vehicle_id_1 != a.vehicle_id_2 for a in alerts))

    def test_estrictamente_menor(self):
        a = next(p for p in self.positions if p.vehicle_id == "90001")
        b = next(p for p in self.positions if p.vehicle_id == "90003")
        d = haversine_meters(a.latitude, a.longitude, b.latitude, b.longitude)
        self.assertEqual(find_alerts([a, b], d, NOW), [])         # igual -> NO
        self.assertEqual(len(find_alerts([a, b], d + 0.01, NOW)), 1)

    def test_misma_posicion_aunque_no_sean_consecutivos(self):
        # Caso real (14461 y 14467): mismas coordenadas, rumbos opuestos
        a = next(p for p in self.positions if p.vehicle_id == "90001")
        a = replace(a, heading_deg=0.0)
        b = replace(a, vehicle_id="90777", heading_deg=180.0)
        al = find_alerts([a, b], 1000, NOW)[0]
        self.assertEqual(al.category, "misma_posicion")

    def test_la_alerta_lleva_lo_que_pide_el_enunciado(self):
        al = find_alerts(self.positions, 1000, NOW)[0]
        for campo in ("vehicle_id_1", "vehicle_id_2", "latitude_1", "longitude_1",
                      "latitude_2", "longitude_2", "distance_meters",
                      "threshold_meters", "captured_at"):
            self.assertIsNotNone(getattr(al, campo), campo)


class TestHipotesis(unittest.TestCase):
    """Lectura 1 y luego lectura 2: los trenes se mueven y ya hay rumbo."""

    def setUp(self):
        self.state = CollectorState()
        _, self.alerts_1 = run_once(self.state, LECTURA_1)
        _, self.alerts_2 = run_once(self.state, LECTURA_2)

    def categoria(self, alerts, id1, id2):
        return next(a for a in alerts
                    if {a.vehicle_id_1, a.vehicle_id_2} == {id1, id2})

    def test_paridad_y_consecutivos(self):
        self.assertEqual(parity("18128"), "par")
        self.assertEqual(parity("18129"), "impar")
        self.assertIsNone(parity("ABC"))
        self.assertTrue(are_consecutive("18128", "18129"))
        self.assertFalse(are_consecutive("18128", "18130"))

    def test_mismo_tren_duplicado(self):
        al = self.categoria(self.alerts_2, "90050", "90051")
        self.assertEqual(al.category, "misma_posicion")

    def test_h3_estacion(self):
        al = self.categoria(self.alerts_2, "90030", "90041")
        self.assertEqual(al.category, "en_estacion")

    def test_h1_sentidos_opuestos(self):
        al = self.categoria(self.alerts_2, "90010", "90021")
        self.assertEqual(al.category, "sentidos_opuestos")
        self.assertEqual(al.direction_source, "rumbo")

    def test_posible_alcance_sin_rumbo_y_con_rumbo(self):
        al_1 = self.categoria(self.alerts_1, "90001", "90003")
        self.assertEqual(al_1.category, "posible_alcance")
        self.assertEqual(al_1.direction_source, "parada_y_paridad")   # baja confianza
        al_2 = self.categoria(self.alerts_2, "90001", "90003")
        self.assertEqual(al_2.category, "posible_alcance")
        self.assertEqual(al_2.direction_source, "rumbo")              # fiable

    def test_feed_sin_cambios_se_omite(self):
        posiciones, alertas = run_once(self.state, LECTURA_2)   # misma cabecera
        self.assertEqual((posiciones, alertas), ([], []))


if __name__ == "__main__":
    unittest.main()