"""
db.py - FASE 3
==============
Guarda en PostgreSQL las posiciones y las alertas que calcula el colector.

La conexion se configura SOLO con variables de entorno (nunca en el codigo):
    DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD
Si DB_HOST no esta definida, el colector funciona sin base de datos
(como en las fases 1 y 2).
"""
from __future__ import annotations

import logging
import os
import time

import psycopg
from psycopg.types.json import Jsonb

log = logging.getLogger("renfe.db")


# -----------------------------------------------------------------------------
# Las consultas SQL. "ON CONFLICT ... DO NOTHING" = si ya existe, no la repitas.
# -----------------------------------------------------------------------------
INSERT_POSITION = """
    INSERT INTO train_positions (
        vehicle_id, trip_id, route_id, latitude, longitude, current_status,
        stop_id, heading_deg, position_timestamp, received_at, raw_payload)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
    ON CONFLICT (vehicle_id, position_timestamp) DO NOTHING
"""

INSERT_ALERT = """
    INSERT INTO proximity_alerts (
        vehicle_id_1, vehicle_id_2, trip_id_1, trip_id_2,
        latitude_1, longitude_1, latitude_2, longitude_2,
        distance_meters, threshold_meters,
        status_1, status_2, heading_1, heading_2,
        consecutive_numbers, direction_source, category,
        position_timestamp, captured_at)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
            %s, %s, %s, %s, %s, %s, %s, %s, %s)
    ON CONFLICT (vehicle_id_1, vehicle_id_2, position_timestamp) DO NOTHING
"""


def position_row(p) -> tuple:
    """TrainPosition -> fila para INSERT_POSITION (mismo orden de columnas)."""
    return (p.vehicle_id, p.trip_id, p.route_id, p.latitude, p.longitude,
            p.current_status, p.stop_id, p.heading_deg, p.position_timestamp,
            p.received_at, Jsonb(p.raw_payload))


def alert_row(a) -> tuple:
    """ProximityAlert -> fila para INSERT_ALERT (mismo orden de columnas)."""
    return (a.vehicle_id_1, a.vehicle_id_2, a.trip_id_1, a.trip_id_2,
            a.latitude_1, a.longitude_1, a.latitude_2, a.longitude_2,
            a.distance_meters, a.threshold_meters,
            a.status_1, a.status_2, a.heading_1, a.heading_2,
            a.consecutive_numbers, a.direction_source, a.category,
            a.position_timestamp, a.captured_at)


class Store:
    """Conexion a PostgreSQL con reintentos y reconexion automatica."""

    def __init__(self, host: str, port: int, dbname: str, user: str, password: str):
        self.params = dict(host=host, port=port, dbname=dbname,
                           user=user, password=password, connect_timeout=5)
        self.conn: psycopg.Connection | None = None

    @classmethod
    def from_env(cls) -> "Store | None":
        """Crea el Store a partir de las variables de entorno, o None."""
        host = os.getenv("DB_HOST")
        if not host:
            log.info("DB_HOST no definida: se trabaja SIN base de datos")
            return None
        return cls(
            host=host,
            port=int(os.getenv("DB_PORT", "5432")),
            dbname=os.getenv("DB_NAME", "renfe"),
            user=os.getenv("DB_USER", "renfe"),
            password=os.getenv("DB_PASSWORD", ""),
        )

    def connect(self, attempts: int = 30, delay: float = 2.0) -> bool:
        """Intenta conectar varias veces (la base de datos puede tardar en arrancar)."""
        for attempt in range(1, attempts + 1):
            try:
                # autocommit=True: cada transaccion la abrimos nosotros explicitamente
                self.conn = psycopg.connect(**self.params, autocommit=True)
                log.info("Conectado a PostgreSQL en %s:%s",
                         self.params["host"], self.params["port"])
                return True
            except psycopg.OperationalError as e:
                log.warning("Base de datos no disponible (intento %d/%d): %s",
                            attempt, attempts, str(e).strip().splitlines()[0])
                time.sleep(delay)
        log.error("No se pudo conectar a la base de datos")
        return False

    def save(self, positions: list, alerts: list) -> tuple[int, int]:
        """Guarda posiciones y alertas en UNA transaccion: o todo o nada.
        Devuelve (posiciones_nuevas, alertas_nuevas)."""
        if self.conn is None or self.conn.closed:
            if not self.connect(attempts=3):
                return 0, 0
        try:
            with self.conn.transaction():
                with self.conn.cursor() as cur:
                    new_positions = 0
                    for p in positions:
                        cur.execute(INSERT_POSITION, position_row(p))
                        new_positions += cur.rowcount     # 1 si entra, 0 si ya existia
                    new_alerts = 0
                    for a in alerts:
                        cur.execute(INSERT_ALERT, alert_row(a))
                        new_alerts += cur.rowcount
            return new_positions, new_alerts
        except psycopg.OperationalError as e:
            # Conexion perdida: la cerramos y se reconectara en la siguiente lectura
            log.error("Se perdio la conexion con la base de datos: %s", e)
            self.close()
            return 0, 0
        except psycopg.Error as e:
            # Otro error (p. ej. un dato que viola una restriccion): no se guarda nada
            log.error("Error al guardar en la base de datos: %s", e)
            return 0, 0

    def close(self) -> None:
        if self.conn is not None and not self.conn.closed:
            self.conn.close()
        self.conn = None