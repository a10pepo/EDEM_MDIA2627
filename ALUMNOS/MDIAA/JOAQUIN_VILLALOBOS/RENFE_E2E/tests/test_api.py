"""Tests de la API FastAPI sin base de datos real: se sustituye la funcion consultar() por una BD falsa en memoria"""
from datetime import datetime, timedelta, timezone

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import PoolTimeout

import main

AHORA = datetime.now(timezone.utc)
HACE_3_DIAS = AHORA - timedelta(days=3)


def fila_tren(vehicle_id, lat, lon, recibido=AHORA):
    return {
        "vehicle_id": vehicle_id, "trip_id": f"{vehicle_id}-viaje", "stop_id": "S1", "current_status": "IN_TRANSIT_TO",
        "latitude": lat, "longitude": lon, "position_timestamp": recibido - timedelta(hours=1), "received_at": recibido,
        "age_seconds": (AHORA - recibido).total_seconds(),
    }


def fila_alerta(n, a, b, distancia, recibido=AHORA):
    return {
        "id": n, "vehicle_id_a": a, "trip_id_a": None, "latitude_a": 40.0, "longitude_a": -3.0,
        "vehicle_id_b": b, "trip_id_b": None, "latitude_b": 40.001, "longitude_b": -3.0,
        "distance_meters": distancia, "threshold_meters": 1000.0, "position_timestamp": None, "received_at": recibido,
    }


class BDFalsa:
    """Responde a cada consulta de main.py segun su texto, y apunta los parametros recibidos"""

    def __init__(self):
        self.trenes = {
            "A": fila_tren("A", 40.0, -3.0),
            "B": fila_tren("B", 40.0045, -3.0),        # ~500 m de A
            "C": fila_tren("C", 40.0, -3.0),           # mismo punto que A
            "VIEJO": fila_tren("VIEJO", 41.0, -4.0, recibido=HACE_3_DIAS),
        }
        self.alertas = [fila_alerta(2, "A", "B", 500.4), fila_alerta(1, "A", "D", 900.0, recibido=AHORA - timedelta(minutes=5))]
        self.parametros = []

    def __call__(self, sql, parametros=()):
        self.parametros.append(parametros)
        if "WHERE vehicle_id = %s" in sql:
            t = self.trenes.get(parametros[0])
            return [t] if t else []
        if "SELECT max(received_at)" in sql:
            return [{"m": AHORA}]
        if "DISTINCT ON" in sql:
            return [t for t in self.trenes.values() if t["received_at"] == AHORA]
        if "WHERE received_at = %s" in sql:
            return [{"vehicle_id_a": "A", "vehicle_id_b": "B"}]
        if "FROM train_alerts" in sql:
            return self.alertas
        if "::timestamptz" in sql:
            return [{"r": True}]
        raise AssertionError(f"Consulta no prevista en el test: {sql}")


@pytest.fixture
def bd(monkeypatch):
    falsa = BDFalsa()
    monkeypatch.setattr(main, "consultar", falsa)
    return falsa


@pytest.fixture
def cliente():
    return TestClient(main.app)            # sin "with": no se ejecuta el lifespan, asi que no se abre el pool


# ---------------------------------------------------------------- Swagger

def test_swagger_y_endpoints_documentados(cliente):
    assert cliente.get("/docs").status_code == 200
    rutas = cliente.get("/openapi.json").json()["paths"]
    for ruta in ("/getAlertas", "/getTren/{id}", "/getDistancia/{trenId1}/{trenId2}", "/getPosiciones", "/health"):
        assert ruta in rutas


# ---------------------------------------------------------------- /getTren

def test_get_tren(cliente, bd):
    r = cliente.get("/getTren/A")
    assert r.status_code == 200
    cuerpo = r.json()
    assert cuerpo["vehicle_id"] == "A"
    assert cuerpo["is_recent"] is True
    assert cuerpo["received_at"].endswith("Z") or "+00:00" in cuerpo["received_at"]   # UTC


def test_get_tren_antiguo_no_es_reciente(cliente, bd):
    assert cliente.get("/getTren/VIEJO").json()["is_recent"] is False


def test_get_tren_inexistente_404(cliente, bd):
    r = cliente.get("/getTren/NOEXISTE")
    assert r.status_code == 404
    assert "NOEXISTE" in r.json()["detail"]


# ---------------------------------------------------------------- /getDistancia

def test_get_distancia(cliente, bd):
    r = cliente.get("/getDistancia/A/B")
    assert r.status_code == 200
    cuerpo = r.json()
    assert cuerpo["distance_meters"] == pytest.approx(500.4, abs=0.2)
    assert cuerpo["threshold_meters"] == 1000.0
    assert cuerpo["would_alert"] is True
    assert {cuerpo["train_1"]["vehicle_id"], cuerpo["train_2"]["vehicle_id"]} == {"A", "B"}


def test_get_distancia_mismo_punto_no_alerta(cliente, bd):
    # Misma regla que el colector: a menos de 1 m es el mismo tren fisico
    cuerpo = cliente.get("/getDistancia/A/C").json()
    assert cuerpo["distance_meters"] == 0
    assert cuerpo["would_alert"] is False


def test_get_distancia_lejos_no_alerta(cliente, bd, monkeypatch):
    monkeypatch.setattr(main, "UMBRAL_METROS", 400.0)
    assert cliente.get("/getDistancia/A/B").json()["would_alert"] is False


def test_get_distancia_mismo_tren_422(cliente, bd):
    assert cliente.get("/getDistancia/A/A").status_code == 422


@pytest.mark.parametrize("ruta", ["/getDistancia/A/NOEXISTE", "/getDistancia/NOEXISTE/A"])
def test_get_distancia_tren_inexistente_404(cliente, bd, ruta):
    assert cliente.get(ruta).status_code == 404


def test_get_distancia_posicion_antigua_409(cliente, bd):
    r = cliente.get("/getDistancia/A/VIEJO")
    assert r.status_code == 409
    assert "VIEJO" in r.json()["detail"]


# ---------------------------------------------------------------- /getAlertas

def test_get_alertas(cliente, bd):
    r = cliente.get("/getAlertas")
    assert r.status_code == 200
    alertas = r.json()
    assert [a["id"] for a in alertas] == [2, 1]
    for campo in ("vehicle_id_a", "vehicle_id_b", "distance_meters", "threshold_meters", "received_at"):
        assert campo in alertas[0]


def test_get_alertas_limite_por_defecto_50(cliente, bd):
    cliente.get("/getAlertas")
    assert bd.parametros[-1] == (50,)


def test_get_alertas_limite_y_desde_llegan_a_la_consulta(cliente, bd):
    cliente.get("/getAlertas", params={"limit": 7, "desde": "2026-11-30T10:00:00Z"})
    desde, limite = bd.parametros[-1]
    assert limite == 7
    assert desde == datetime(2026, 11, 30, 10, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 501}, {"limit": "muchos"}, {"desde": "ayer"}])
def test_get_alertas_parametros_invalidos_422(cliente, bd, params):
    assert cliente.get("/getAlertas", params=params).status_code == 422


def test_get_alertas_ordenadas_de_mas_reciente_a_mas_antigua():
    # El orden lo hace SQL: se comprueba que la consulta lo pide
    import inspect
    fuente = inspect.getsource(main.get_alertas)
    assert "ORDER BY received_at DESC" in fuente


# ---------------------------------------------------------------- /getPosiciones y /health

def test_get_posiciones(cliente, bd):
    cuerpo = cliente.get("/getPosiciones").json()
    assert cuerpo["count"] == 3                                 # el tren VIEJO no es reciente
    en_alerta = {t["vehicle_id"] for t in cuerpo["trains"] if t["alerting"]}
    assert en_alerta == {"A", "B"}
    assert cuerpo["threshold_meters"] == 1000.0
    assert cuerpo["freshness_seconds"] == 120


def test_health(cliente, bd):
    assert cliente.get("/health").json() == {"db": "ok", "last_received_at": AHORA.isoformat().replace("+00:00", "Z"), "data_recent": True}


# ---------------------------------------------------------------- Base de datos caida -> 503

@pytest.mark.parametrize("error", [psycopg.OperationalError("conexion rechazada"), PoolTimeout("sin conexiones libres")])
@pytest.mark.parametrize("ruta", ["/getAlertas", "/getTren/A", "/getDistancia/A/B", "/getPosiciones", "/health"])
def test_bd_caida_responde_503(cliente, monkeypatch, error, ruta):
    def falla(*args, **kwargs):
        raise error
    monkeypatch.setattr(main, "consultar", falla)
    r = cliente.get(ruta)
    assert r.status_code == 503
    assert r.json() == {"detail": "Base de datos no disponible"}
