"""
renfe_collector.py - FASES 1 y 3
================================
Lee las posiciones GPS de los trenes AV/LD/MD de Renfe (GTFS Realtime, JSON)
y genera una alerta cuando dos trenes distintos estan a menos de
ALERT_DISTANCE_METERS metros. Si DB_HOST esta definida (Fase 3), guarda
posiciones y alertas en PostgreSQL.

Cada alerta se clasifica segun nuestras hipotesis:
  H1. Solo consideramos alcance (mismo sentido), no choque frontal.
  H2. Entre dos puntos de la red hay un unico camino: dos trenes cercanos
      que van en el mismo sentido comparten via.
  H3. En una estacion no hay riesgo: si un tren esta parado, el otro entra
      por otra via.

AVISO: datos orientativos (retraso ~15 s, error GPS, solo trenes de Renfe).
Esto es un ejercicio academico, NO un sistema de seguridad ferroviaria.

Uso (desde la carpeta collector/):
    python3 renfe_collector.py                     # bucle contra la API
    python3 renfe_collector.py --once              # una lectura de la API
    python3 renfe_collector.py --sample ../data/ejemplo_lectura_1.json ../data/ejemplo_lectura_2.json
"""
from __future__ import annotations   # permite "str | None" tambien en Python 3.9

import argparse
import itertools
import json
import logging
import math
import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone

import requests

from db import Store


# =============================================================================
# PASO 1 - CONFIGURACION (variables de entorno con valor por defecto)
# =============================================================================
FEED_URL = os.getenv("FEED_URL", "https://gtfsrt.renfe.com/vehicle_positions_LD.json")
ALERT_DISTANCE_METERS = float(os.getenv("ALERT_DISTANCE_METERS", "1000"))
# Renfe actualiza cada ~15 s: consultar mas rapido solo repetiria datos.
POLL_INTERVAL_SECONDS = max(15, int(os.getenv("POLL_INTERVAL_SECONDS", "30")))
REQUEST_TIMEOUT_SECONDS = int(os.getenv("REQUEST_TIMEOUT_SECONDS", "10"))
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

EARTH_RADIUS_METERS = 6_371_008.8   # radio medio de la Tierra
SAME_POSITION_METERS = 1.0          # por debajo: "misma posicion"
MIN_MOVE_METERS = 50.0              # movimiento minimo para calcular rumbo
SAME_DIRECTION_MAX_DEGREES = 45.0   # diferencia maxima de rumbo = "mismo sentido"

logging.basicConfig(level=LOG_LEVEL,
                    format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("renfe")


# =============================================================================
# PASO 2 - MODELOS DE DATOS
# =============================================================================
@dataclass
class TrainPosition:
    vehicle_id: str                       # numero de tren comercial (5 digitos)
    trip_id: str | None
    route_id: str | None                  # Renfe no lo envia: casi siempre None
    latitude: float
    longitude: float
    current_status: str | None            # STOPPED_AT / IN_TRANSIT_TO
    stop_id: str | None                   # parada actual o siguiente
    position_timestamp: datetime | None   # hora de la posicion (cabecera)
    received_at: datetime                 # hora en que la leimos nosotros
    raw_payload: dict                     # la entidad original del JSON
    heading_deg: float | None = None      # rumbo 0-360 (se calcula en el PASO 7)


@dataclass
class ProximityAlert:
    # --- Lo que exige el enunciado ---
    vehicle_id_1: str
    vehicle_id_2: str
    trip_id_1: str | None
    trip_id_2: str | None
    latitude_1: float
    longitude_1: float
    latitude_2: float
    longitude_2: float
    distance_meters: float
    threshold_meters: float
    captured_at: datetime                 # hora en que la detectamos
    position_timestamp: datetime | None   # hora del feed (para deduplicar en SQL)
    # --- Contexto segun nuestras hipotesis (no filtra nada) ---
    status_1: str | None
    status_2: str | None
    heading_1: float | None
    heading_2: float | None
    consecutive_numbers: bool
    direction_source: str | None          # "rumbo" / "parada_y_paridad" / None
    category: str                         # ver PASO 9


@dataclass
class CollectorState:
    """Lo que el colector recuerda entre una lectura y la siguiente."""
    last_feed_timestamp: datetime | None = None
    last_positions: dict = field(default_factory=dict)   # vehicle_id -> TrainPosition


# =============================================================================
# PASO 3 - DESCARGAR LOS DATOS (o leerlos de un fichero)
# =============================================================================
def fetch_feed(url: str) -> dict | None:
    """Descarga el JSON de Renfe. Ante cualquier fallo devuelve None."""
    try:
        resp = requests.get(
            url,
            timeout=REQUEST_TIMEOUT_SECONDS,
            headers={"Accept": "application/json",
                     "User-Agent": "EDEM-MDIA-renfe-collector/1.0"},
        )
        resp.raise_for_status()                       # 4xx / 5xx -> excepcion
    except requests.exceptions.Timeout:
        log.error("Timeout: Renfe no respondio en %s s", REQUEST_TIMEOUT_SECONDS)
        return None
    except requests.exceptions.HTTPError as e:
        log.error("Error HTTP %s al consultar %s", e.response.status_code, url)
        return None
    except requests.exceptions.RequestException as e:
        log.error("Error de red: %s", e)
        return None

    if not resp.content.strip():
        log.warning("Respuesta vacia")
        return None
    try:
        return resp.json()
    except ValueError:
        log.error("La respuesta no es JSON valido (ha cambiado el formato?)")
        return None


def load_sample(path: str) -> dict | None:
    """Lee un JSON guardado en disco (para trabajar sin conexion)."""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        log.error("No se pudo leer %s: %s", path, e)
        return None


# =============================================================================
# PASO 4 - CONVERTIR EL JSON EN FICHAS DE TREN
# =============================================================================
def pick(d, *keys):
    """Primer valor no vacio entre varias claves posibles.
    Acepta camelCase (tripId) y snake_case (trip_id)."""
    if not isinstance(d, dict):
        return None
    for k in keys:
        v = d.get(k)
        if v not in (None, ""):
            return v
    return None


def parse_unix_timestamp(value) -> datetime | None:
    """'1794494870' (segundos desde 1970) -> fecha en UTC."""
    try:
        seconds = int(value)
    except (TypeError, ValueError):
        return None
    if seconds <= 0:
        return None
    return datetime.fromtimestamp(seconds, tz=timezone.utc)


def parse_entity(entity: dict, header_ts: datetime | None,
                 received_at: datetime) -> TrainPosition | None:
    """Convierte UNA entidad del feed en un TrainPosition (o None si no vale)."""
    vp = entity.get("vehicle")                        # VehiclePosition
    if not isinstance(vp, dict):
        return None
    position = vp.get("position") or {}
    trip = vp.get("trip") or {}
    descriptor = vp.get("vehicle") or {}              # el "vehicle" de dentro

    lat = pick(position, "latitude")
    lon = pick(position, "longitude")
    if not valid_coordinates(lat, lon):               # -> PASO 5
        return None

    vehicle_id = pick(descriptor, "id", "label") or entity.get("id")
    if not vehicle_id:
        return None

    return TrainPosition(
        vehicle_id=str(vehicle_id),
        trip_id=pick(trip, "tripId", "trip_id"),
        route_id=pick(trip, "routeId", "route_id"),
        latitude=float(lat),
        longitude=float(lon),
        current_status=pick(vp, "currentStatus", "current_status"),
        stop_id=pick(vp, "stopId", "stop_id"),
        # Renfe no manda hora por tren: si falta, usamos la de la cabecera.
        position_timestamp=parse_unix_timestamp(pick(vp, "timestamp")) or header_ts,
        received_at=received_at,
        raw_payload=entity,
    )


# =============================================================================
# PASO 5 - VALIDAR Y QUITAR DUPLICADOS
# =============================================================================
def valid_coordinates(lat, lon) -> bool:
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return False
    if math.isnan(lat) or math.isnan(lon):
        return False
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return False
    if lat == 0 and lon == 0:                         # GPS sin senal
        return False
    return True


def parse_positions(feed: dict, received_at: datetime) -> list[TrainPosition]:
    """Parsea el feed entero, descarta lo invalido y deja un registro por tren."""
    entities = feed.get("entity") or []
    if not entities:
        log.warning("El feed no trae trenes (normal de madrugada)")
        return []

    header_ts = parse_unix_timestamp(pick(feed.get("header"), "timestamp"))
    by_vehicle: dict[str, TrainPosition] = {}
    invalid = duplicated = 0

    for entity in entities:
        tp = parse_entity(entity, header_ts, received_at)
        if tp is None:
            invalid += 1
            continue
        if tp.vehicle_id in by_vehicle:
            # Renfe repite el mismo numero de tren con varios tripId.
            duplicated += 1
            continue
        by_vehicle[tp.vehicle_id] = tp

    log.info("Entidades: %d | validas: %d | invalidas: %d | duplicadas: %d",
             len(entities), len(by_vehicle), invalid, duplicated)
    return list(by_vehicle.values())


# =============================================================================
# PASO 6 - GEOMETRIA: DISTANCIA (Haversine) Y RUMBO
# =============================================================================
def haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distancia en metros sobre la superficie de la Tierra."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = (math.sin(d_phi / 2) ** 2
         + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2)
    return 2 * EARTH_RADIUS_METERS * math.asin(math.sqrt(a))


def bearing_degrees(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Rumbo para ir del punto 1 al punto 2: 0 = norte, 90 = este,
    180 = sur, 270 = oeste."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_lambda = math.radians(lon2 - lon1)
    y = math.sin(d_lambda) * math.cos(phi2)
    x = (math.cos(phi1) * math.sin(phi2)
         - math.sin(phi1) * math.cos(phi2) * math.cos(d_lambda))
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def angle_difference(a: float, b: float) -> float:
    """Diferencia entre dos rumbos, de 0 a 180 grados (350 y 10 -> 20)."""
    diff = abs(a - b) % 360
    return min(diff, 360 - diff)


# =============================================================================
# PASO 7 - RUMBO DE CADA TREN A PARTIR DE LA LECTURA ANTERIOR
# =============================================================================
def update_headings(positions: list[TrainPosition], state: CollectorState) -> None:
    """Calcula el rumbo de cada tren comparando con su posicion anterior."""
    for tp in positions:
        prev = state.last_positions.get(tp.vehicle_id)
        if prev is None:
            continue                                  # primera vez que lo vemos
        moved = haversine_meters(prev.latitude, prev.longitude,
                                 tp.latitude, tp.longitude)
        if moved >= MIN_MOVE_METERS:
            tp.heading_deg = round(bearing_degrees(prev.latitude, prev.longitude,
                                                   tp.latitude, tp.longitude), 1)
        else:
            tp.heading_deg = prev.heading_deg         # casi quieto: conserva el anterior
    state.last_positions = {tp.vehicle_id: tp for tp in positions}


# =============================================================================
# PASO 8 - MISMO SENTIDO? (con rumbo, o con parada + paridad si no hay rumbo)
# =============================================================================
def parity(vehicle_id: str) -> str | None:
    """Paridad del numero de tren. Segun Adif indica el sentido dentro de
    cada linea (no es 'hacia Madrid'), por eso solo sirve como aproximacion."""
    if not vehicle_id.isdigit():
        return None
    return "par" if int(vehicle_id) % 2 == 0 else "impar"


def are_consecutive(id1: str, id2: str) -> bool:
    """18128 y 18129 -> True. Adif usa numeros consecutivos para un mismo
    tren que cambia de paridad."""
    return id1.isdigit() and id2.isdigit() and abs(int(id1) - int(id2)) == 1


def same_direction(a: TrainPosition, b: TrainPosition) -> tuple[bool | None, str | None]:
    """Devuelve (mismo_sentido, fuente). mismo_sentido = None si no se sabe."""
    # 1) Fiable: ambos tienen rumbo calculado.
    if a.heading_deg is not None and b.heading_deg is not None:
        diff = angle_difference(a.heading_deg, b.heading_deg)
        return diff < SAME_DIRECTION_MAX_DEGREES, "rumbo"
    # 2) Aproximacion: misma siguiente parada y misma paridad.
    if (a.stop_id and a.stop_id == b.stop_id
            and parity(a.vehicle_id) is not None
            and parity(a.vehicle_id) == parity(b.vehicle_id)):
        return True, "parada_y_paridad"
    # 3) No lo sabemos.
    return None, None


# =============================================================================
# PASO 9 - COMPARAR PAREJAS, GENERAR Y CLASIFICAR ALERTAS
# =============================================================================
def classify(a: TrainPosition, b: TrainPosition, distance: float,
             direction: bool | None) -> str:
    """Una categoria por alerta. El orden de las comprobaciones importa."""
    if distance < SAME_POSITION_METERS:
        return "misma_posicion"            # acoplados, duplicado o fijada a estacion
    if "STOPPED_AT" in (a.current_status, b.current_status):
        return "en_estacion"               # H3
    if direction is False:
        return "sentidos_opuestos"         # H1: no consideramos choque frontal
    if direction is True:
        return "posible_alcance"           # H1 + H2: el caso que nos importa
    return "sentido_desconocido"


def find_alerts(positions: list[TrainPosition], threshold: float,
                captured_at: datetime) -> list[ProximityAlert]:
    alerts = []
    # combinations(lista, 2): cada pareja UNA sola vez y nunca (A, A).
    for a, b in itertools.combinations(positions, 2):
        d = haversine_meters(a.latitude, a.longitude, b.latitude, b.longitude)
        if d >= threshold:                            # alerta solo si d < umbral
            continue
        if b.vehicle_id < a.vehicle_id:               # pareja siempre ordenada:
            a, b = b, a                               # (A,B) y (B,A) son la misma
        consecutive = are_consecutive(a.vehicle_id, b.vehicle_id)
        direction, source = same_direction(a, b)
        category = classify(a, b, d, direction)
        if category not in ("posible_alcance", "sentidos_opuestos"):
            source = None                 # el sentido no ha decidido nada aqui
        alerts.append(ProximityAlert(
            vehicle_id_1=a.vehicle_id, vehicle_id_2=b.vehicle_id,
            trip_id_1=a.trip_id, trip_id_2=b.trip_id,
            latitude_1=a.latitude, longitude_1=a.longitude,
            latitude_2=b.latitude, longitude_2=b.longitude,
            distance_meters=round(d, 1),
            threshold_meters=threshold,
            captured_at=captured_at,
            position_timestamp=a.position_timestamp,
            status_1=a.current_status, status_2=b.current_status,
            heading_1=a.heading_deg, heading_2=b.heading_deg,
            consecutive_numbers=consecutive,
            direction_source=source,
            category=category,
        ))
    alerts.sort(key=lambda al: al.distance_meters)
    return alerts


def describe(al: ProximityAlert) -> str:
    """Texto de una alerta para el log."""
    source = f" (segun {al.direction_source})" if al.direction_source else ""
    return (f"ALERTA [{al.category}{source}] {al.vehicle_id_1} <-> {al.vehicle_id_2}: "
            f"{al.distance_meters:.1f} m < {al.threshold_meters:.0f} m | "
            f"({al.latitude_1:.5f}, {al.longitude_1:.5f}) / "
            f"({al.latitude_2:.5f}, {al.longitude_2:.5f})")


# =============================================================================
# PASO 10 - UN CICLO COMPLETO Y EL BUCLE
# =============================================================================
def run_once(state: CollectorState, sample_path: str | None = None,
             store: Store | None = None):
    """Una lectura completa. Devuelve (posiciones, alertas)."""
    received_at = datetime.now(timezone.utc)
    feed = load_sample(sample_path) if sample_path else fetch_feed(FEED_URL)
    if feed is None:
        return [], []

    # Si Renfe no ha actualizado desde la ultima lectura, no repetimos nada.
    feed_ts = parse_unix_timestamp(pick(feed.get("header"), "timestamp"))
    if feed_ts is not None and feed_ts == state.last_feed_timestamp:
        log.info("Feed sin cambios desde la ultima lectura (%s): se omite", feed_ts)
        return [], []
    state.last_feed_timestamp = feed_ts

    positions = parse_positions(feed, received_at)
    update_headings(positions, state)

    for p in positions[:10]:
        heading = f"{p.heading_deg:5.1f}" if p.heading_deg is not None else "  -  "
        log.info("  tren %-6s (%.5f, %.5f) %-13s rumbo=%s parada=%s",
                 p.vehicle_id, p.latitude, p.longitude, p.current_status,
                 heading, p.stop_id)
    if len(positions) > 10:
        log.info("  ... y %d trenes mas", len(positions) - 10)

    alerts = find_alerts(positions, ALERT_DISTANCE_METERS, received_at)
    for al in alerts:
        log.warning(describe(al))
    log.info("%d alertas con umbral %.0f m", len(alerts), ALERT_DISTANCE_METERS)

    if store is not None:                             # FASE 3: guardar en SQL
        new_positions, new_alerts = store.save(positions, alerts)
        log.info("Guardado en BD: %d posiciones nuevas, %d alertas nuevas",
                 new_positions, new_alerts)
    return positions, alerts


def main():
    parser = argparse.ArgumentParser(description="Colector de posiciones Renfe")
    parser.add_argument("--once", action="store_true",
                        help="hacer una sola lectura de la API")
    parser.add_argument("--sample", nargs="+", metavar="FICHERO",
                        help="usar ficheros JSON locales (uno por lectura, en orden)")
    args = parser.parse_args()
    state = CollectorState()
    store = Store.from_env()                          # None si no hay DB_HOST
    if store is not None and not store.connect():
        raise SystemExit(1)                           # sin BD no tiene sentido seguir

    log.info("Umbral: %.0f m | Intervalo: %d s | Fuente: %s",
             ALERT_DISTANCE_METERS, POLL_INTERVAL_SECONDS,
             "ficheros locales" if args.sample else FEED_URL)

    if args.sample:
        for i, path in enumerate(args.sample, start=1):
            log.info("===== Lectura %d: %s =====", i, path)
            run_once(state, path, store)
        return

    if args.once:
        run_once(state, store=store)
        return

    while True:
        try:
            run_once(state, store=store)
        except Exception:                             # que nada tumbe el bucle
            log.exception("Error inesperado en el ciclo")
        time.sleep(POLL_INTERVAL_SECONDS)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log.info("Detenido por el usuario")