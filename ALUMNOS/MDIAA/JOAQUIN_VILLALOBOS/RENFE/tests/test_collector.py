"""Tests del colector: validacion, deduplicacion, alertas y errores de la fuente"""
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
import requests

import renfe_collector as rc

EJEMPLO = Path(__file__).resolve().parent.parent / "sample" / "vehicle_positions_sample.json"
AHORA = datetime(2026, 11, 30, 14, 0, tzinfo=timezone.utc)


def tren(vehicle_id="T1", lat=40.0, lon=-3.0, **extra):
    """Un tren con la forma del feed GTFS-RT de Renfe"""
    v = {"vehicle": {"id": vehicle_id}, "position": {"latitude": lat, "longitude": lon}, "trip": {"tripId": f"{vehicle_id}-viaje"}}
    v.update(extra)
    return {"id": f"VP_{vehicle_id}", "vehicle": v}


def posicion(vehicle_id, lat, lon):
    return rc.estructurar_tren(tren(vehicle_id, lat, lon), AHORA, AHORA)


@pytest.fixture
def umbral_1000(monkeypatch):
    monkeypatch.setattr(rc, "UMBRAL_METROS", 1000.0)


# ---------------------------------------------------------------- estructurar_tren (validacion de UN tren)

def test_tren_valido_extrae_todos_los_campos():
    r = rc.estructurar_tren(tren("T1", 40.1, -3.2, stopId="S1", currentStatus="STOPPED_AT"), AHORA, AHORA)
    assert r["vehicle_id"] == "T1"
    assert (r["latitude"], r["longitude"]) == (40.1, -3.2)
    assert r["trip_id"] == "T1-viaje"
    assert r["stop_id"] == "S1"
    assert r["current_status"] == "STOPPED_AT"
    assert r["route_id"] is None                     # no viene en el feed
    assert r["received_at"] == AHORA
    assert r["raw_payload"]["id"] == "VP_T1"         # se guarda el original


def test_campos_opcionales_ausentes_quedan_vacios():
    r = rc.estructurar_tren({"vehicle": {"vehicle": {"id": "T1"}, "position": {"latitude": 40, "longitude": -3}}}, None, AHORA)
    assert r["trip_id"] is None and r["stop_id"] is None and r["current_status"] is None
    assert r["position_timestamp"] is None


@pytest.mark.parametrize("entrada", [
    {},                                                                          # sin vehicle
    {"vehicle": {"position": {"latitude": 40, "longitude": -3}}},               # sin id
    {"vehicle": {"vehicle": {"id": "T1"}}},                                      # sin posicion
    {"vehicle": {"vehicle": {"id": "T1"}, "position": {"latitude": 40}}},       # sin longitud
])
def test_faltan_datos_imprescindibles(entrada):
    assert rc.estructurar_tren(entrada, AHORA, AHORA) is None


@pytest.mark.parametrize("lat, lon", [
    (91, -3), (-90.1, -3),          # latitud fuera de rango
    (40, 180.5), (40, -181),        # longitud fuera de rango
    ("40.1", -3), (40, "-3"),       # texto en vez de numero
    (True, -3), (40, False),        # booleanos: en Python un bool cuenta como int, pero no es una coordenada
    (None, -3),
])
def test_coordenadas_invalidas(lat, lon):
    assert rc.estructurar_tren(tren("T1", lat, lon), AHORA, AHORA) is None


@pytest.mark.parametrize("lat, lon", [(90, 180), (-90, -180), (0, 0), (40, -3)])
def test_coordenadas_en_el_limite_son_validas(lat, lon):
    assert rc.estructurar_tren(tren("T1", lat, lon), AHORA, AHORA) is not None


# ---------------------------------------------------------------- estructurar_lectura (feed completo)

def test_lectura_de_ejemplo_descarta_y_deduplica():
    datos = json.loads(EJEMPLO.read_text(encoding="utf-8"))
    posiciones = rc.estructurar_lectura(datos, AHORA)
    ids = [p["vehicle_id"] for p in posiciones]
    assert len(datos["entity"]) == 9
    assert len(posiciones) == 5                       # 3 invalidos y 1 duplicado fuera (lo documentado en el README)
    assert len(ids) == len(set(ids))                  # ningun tren repetido


def test_duplicado_se_queda_con_la_primera_aparicion():
    datos = {"entity": [tren("T1", 40.0, -3.0), tren("T1", 41.0, -4.0)]}
    posiciones = rc.estructurar_lectura(datos, AHORA)
    assert len(posiciones) == 1
    assert posiciones[0]["latitude"] == 40.0


def test_hora_de_posicion_sale_del_header_en_utc():
    datos = {"header": {"timestamp": "1794494720"}, "entity": [tren()]}
    p = rc.estructurar_lectura(datos, AHORA)[0]
    assert p["position_timestamp"] == datetime.fromtimestamp(1794494720, tz=timezone.utc)
    assert p["position_timestamp"].tzinfo is not None


def test_sin_header_la_hora_de_posicion_queda_vacia():
    assert rc.estructurar_lectura({"entity": [tren()]}, AHORA)[0]["position_timestamp"] is None


# ---------------------------------------------------------------- calcular_alertas

def test_alerta_del_ejemplo(umbral_1000):
    datos = json.loads(EJEMPLO.read_text(encoding="utf-8"))
    alertas = rc.calcular_alertas(rc.estructurar_lectura(datos, AHORA))
    assert len(alertas) == 1
    a = alertas[0]
    assert (a["vehicle_id_a"], a["vehicle_id_b"]) == ("T0001", "T0002")
    assert a["distancia_m"] == pytest.approx(500.4, abs=0.1)
    assert a["umbral_m"] == 1000.0


def test_alerta_incluye_lo_que_pide_el_enunciado(umbral_1000):
    a = rc.calcular_alertas([posicion("A", 40.0, -3.0), posicion("B", 40.001, -3.0)])[0]
    # ambos trenes, sus coordenadas, la distancia y la hora de captura
    for campo in ("vehicle_id_a", "vehicle_id_b", "lat_a", "lon_a", "lat_b", "lon_b", "distancia_m", "umbral_m", "received_at"):
        assert a[campo] is not None, campo


def test_umbral_estricto(monkeypatch):
    a, b = posicion("A", 40.0, -3.0), posicion("B", 40.001, -3.0)          # ~111 m
    distancia = rc.distancia_metros(40.0, -3.0, 40.001, -3.0)
    monkeypatch.setattr(rc, "UMBRAL_METROS", distancia)                    # umbral EXACTAMENTE igual -> no alerta
    assert rc.calcular_alertas([a, b]) == []
    monkeypatch.setattr(rc, "UMBRAL_METROS", distancia + 0.01)
    assert len(rc.calcular_alertas([a, b])) == 1


def test_umbral_configurable(monkeypatch):
    posiciones = [posicion("A", 40.0, -3.0), posicion("B", 40.0045, -3.0)]  # ~500 m
    monkeypatch.setattr(rc, "UMBRAL_METROS", 400.0)
    assert rc.calcular_alertas(posiciones) == []
    monkeypatch.setattr(rc, "UMBRAL_METROS", 600.0)
    assert len(rc.calcular_alertas(posiciones)) == 1


def test_cada_pareja_una_sola_vez_y_nunca_consigo_mismo(umbral_1000):
    # 4 trenes todos cerca entre si -> 4*3/2 = 6 parejas, ni A-A ni A-B y B-A a la vez
    posiciones = [posicion(i, 40.0 + n * 0.001, -3.0) for n, i in enumerate("ABCD")]
    alertas = rc.calcular_alertas(posiciones)
    parejas = [(a["vehicle_id_a"], a["vehicle_id_b"]) for a in alertas]
    assert len(parejas) == 6
    assert len(set(parejas)) == 6
    assert all(x != y for x, y in parejas)


def test_el_id_menor_siempre_va_en_a(umbral_1000):
    # El orden de entrada no importa: A-B y B-A son la misma fila en la BD
    alertas = rc.calcular_alertas([posicion("Z9", 40.0, -3.0), posicion("A1", 40.001, -3.0)])
    assert (alertas[0]["vehicle_id_a"], alertas[0]["vehicle_id_b"]) == ("A1", "Z9")
    assert alertas[0]["lat_a"] == 40.001                  # y sus coordenadas viajan con el


def test_mismo_punto_no_alerta(umbral_1000):
    assert rc.calcular_alertas([posicion("A", 40.0, -3.0), posicion("B", 40.0, -3.0)]) == []


def test_mismo_vehiculo_en_dos_filas_no_se_compara(umbral_1000):
    assert rc.calcular_alertas([posicion("A", 40.0, -3.0), posicion("A", 40.001, -3.0)]) == []


def test_sin_trenes_o_uno_solo_no_hay_alertas(umbral_1000):
    assert rc.calcular_alertas([]) == []
    assert rc.calcular_alertas([posicion("A", 40.0, -3.0)]) == []


# ---------------------------------------------------------------- obtener_datos (errores de la fuente)

class RespuestaFalsa:
    def __init__(self, estado=200, cuerpo=None, json_invalido=False):
        self.estado, self.cuerpo, self.json_invalido = estado, cuerpo, json_invalido

    def raise_for_status(self):
        if self.estado >= 400:
            raise requests.HTTPError(f"HTTP {self.estado}")

    def json(self):
        if self.json_invalido:
            raise ValueError("no es JSON")
        return self.cuerpo


def test_respuesta_correcta(monkeypatch):
    monkeypatch.setattr(rc.requests, "get", lambda *a, **k: RespuestaFalsa(cuerpo={"entity": []}))
    assert rc.obtener_datos() == {"entity": []}


@pytest.mark.parametrize("fallo", [
    lambda *a, **k: RespuestaFalsa(estado=503),                                    # error HTTP
    lambda *a, **k: RespuestaFalsa(json_invalido=True),                           # no es JSON
    lambda *a, **k: (_ for _ in ()).throw(requests.ConnectionError("sin red")),   # sin conexion
    lambda *a, **k: (_ for _ in ()).throw(requests.Timeout("tarda")),             # timeout
])
def test_errores_de_la_fuente_devuelven_none(monkeypatch, fallo):
    monkeypatch.setattr(rc.requests, "get", fallo)
    assert rc.obtener_datos() is None


def test_usa_timeout(monkeypatch):
    llamadas = {}
    def get_falso(url, **kwargs):
        llamadas.update(kwargs)
        return RespuestaFalsa(cuerpo={})
    monkeypatch.setattr(rc.requests, "get", get_falso)
    rc.obtener_datos()
    assert llamadas.get("timeout")                        # nunca esperar para siempre


def test_modo_sin_conexion_lee_el_fichero(monkeypatch):
    monkeypatch.setattr(rc, "FICHERO_EJEMPLO", str(EJEMPLO))
    monkeypatch.setattr(rc.requests, "get", lambda *a, **k: pytest.fail("no deberia ir a internet"))
    assert len(rc.obtener_datos()["entity"]) == 9


# ---------------------------------------------------------------- procesar_lectura (sin BD)

@pytest.mark.parametrize("respuesta", [None, {}, {"entity": []}])
def test_lectura_vacia_no_rompe(monkeypatch, respuesta):
    monkeypatch.setattr(rc, "obtener_datos", lambda: respuesta)
    rc.procesar_lectura(conexion=None)                    # no debe lanzar excepcion


def test_lectura_completa_sin_bd(monkeypatch, capsys, umbral_1000):
    monkeypatch.setattr(rc, "FICHERO_EJEMPLO", str(EJEMPLO))
    monkeypatch.setattr(rc, "MAPA_SALIDA", "")
    rc.procesar_lectura(conexion=None)
    salida = capsys.readouterr().out
    assert "5 válidos" in salida
    assert "ALERTA  T0001 <-> T0002" in salida
