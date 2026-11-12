"""
main.py - FASE 5: backend con FastAPI
=====================================
API de solo lectura sobre la base de datos que rellena el colector.
Documentacion interactiva (Swagger): http://localhost:8000/docs

Endpoints:
    GET /getAlertas                      alertas, de la mas reciente a la mas antigua
    GET /getTren/{id}                    ultima posicion de un tren (404 si no existe)
    GET /getDistancia/{tren1}/{tren2}    distancia actual entre dos trenes
    GET /getTrenes                       posiciones recientes de todos los trenes (extra)
    GET /health                          estado del servicio y de la base de datos (extra)

AVISO: datos orientativos. NO es un sistema de seguridad ferroviaria.
"""
from __future__ import annotations

import math
import os
from datetime import datetime, timezone
from typing import Literal, Optional

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Path, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from psycopg.rows import dict_row
from pydantic import BaseModel, Field


# =============================================================================
# 1. CONFIGURACION (variables de entorno)
# =============================================================================
DB_PARAMS = dict(
    host=os.getenv("DB_HOST", "localhost"),
    port=int(os.getenv("DB_PORT", "5432")),
    dbname=os.getenv("DB_NAME", "renfe"),
    user=os.getenv("DB_USER", "renfe"),
    password=os.getenv("DB_PASSWORD", ""),
    connect_timeout=5,
)
# Una posicion es "reciente" si tiene menos de estos segundos
MAX_POSITION_AGE_SECONDS = int(os.getenv("MAX_POSITION_AGE_SECONDS", "300"))
# El mismo umbral que usa el colector (para decir si dos trenes estan "cerca")
ALERT_DISTANCE_METERS = float(os.getenv("ALERT_DISTANCE_METERS", "1000"))
# Origenes web que pueden llamar a la API desde el navegador
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "*").split(",")

EARTH_RADIUS_METERS = 6_371_008.8
Category = Literal["misma_posicion", "en_estacion", "sentidos_opuestos",
                   "posible_alcance", "sentido_desconocido"]


# =============================================================================
# 2. MODELOS DE RESPUESTA (Pydantic): la "forma" exacta de cada respuesta
# =============================================================================
class Alerta(BaseModel):
    id: int
    vehicle_id_1: str
    vehicle_id_2: str
    trip_id_1: Optional[str]
    trip_id_2: Optional[str]
    latitude_1: float
    longitude_1: float
    latitude_2: float
    longitude_2: float
    distance_meters: float = Field(description="Distancia medida, en metros")
    threshold_meters: float = Field(description="Umbral configurado cuando se genero")
    category: Category
    direction_source: Optional[str]
    position_timestamp: Optional[datetime] = Field(description="Hora del feed de Renfe (UTC)")
    captured_at: datetime = Field(description="Hora en que se detecto (UTC)")


class ListaAlertas(BaseModel):
    count: int
    alerts: list[Alerta]


class Tren(BaseModel):
    vehicle_id: str
    trip_id: Optional[str]
    route_id: Optional[str]
    latitude: float
    longitude: float
    current_status: Optional[str]
    stop_id: Optional[str]
    heading_deg: Optional[float]
    position_timestamp: Optional[datetime]
    received_at: datetime
    age_seconds: Optional[float] = Field(description="Antiguedad de la posicion, en segundos")
    is_recent: bool = Field(description=f"True si tiene menos de {MAX_POSITION_AGE_SECONDS} s")


class ListaTrenes(BaseModel):
    count: int
    max_age_seconds: int
    generated_at: datetime
    trains: list[Tren]


class Distancia(BaseModel):
    vehicle_id_1: str
    vehicle_id_2: str
    distance_meters: float
    threshold_meters: float
    below_threshold: bool = Field(description="True si la distancia es estrictamente menor que el umbral")
    position_1: Tren
    position_2: Tren
    time_gap_seconds: Optional[float] = Field(
        description="Diferencia entre las horas de las dos posiciones")


class Salud(BaseModel):
    status: Literal["ok", "degraded"]
    database: bool
    latest_position_at: Optional[datetime]


# =============================================================================
# 3. APLICACION, CORS Y CONEXION A LA BASE DE DATOS
# =============================================================================
app = FastAPI(
    title="Renfe - Alertas de proximidad",
    description=("API sobre posiciones de trenes de Renfe (datos abiertos). "
                 "**Ejercicio academico: NO es un sistema de seguridad ferroviaria.**"),
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["GET"],
    allow_headers=["*"],
)


def get_conn():
    """Abre una conexion por peticion y la cierra siempre al terminar."""
    conn = psycopg.connect(**DB_PARAMS, row_factory=dict_row, autocommit=True)
    try:
        yield conn
    finally:
        conn.close()


# Errores de base de datos -> respuestas HTTP claras (en vez de un error 500 generico)
@app.exception_handler(psycopg.OperationalError)
def db_unavailable(request: Request, exc: psycopg.OperationalError):
    return JSONResponse(status_code=503, content={"detail": "Base de datos no disponible"})


@app.exception_handler(psycopg.Error)
def db_error(request: Request, exc: psycopg.Error):
    return JSONResponse(status_code=500, content={"detail": "Error en la base de datos"})


# =============================================================================
# 4. FUNCIONES AUXILIARES
# =============================================================================
def haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Misma formula que el colector (ver collector/renfe_collector.py)."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = (math.sin(d_phi / 2) ** 2
         + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2)
    return 2 * EARTH_RADIUS_METERS * math.asin(math.sqrt(a))


TRAIN_COLUMNS = """vehicle_id, trip_id, route_id, latitude, longitude, current_status,
                   stop_id, heading_deg, position_timestamp, received_at"""


def to_tren(row: dict) -> Tren:
    """Fila de la BD -> modelo Tren, calculando la antiguedad."""
    age = None
    if row["position_timestamp"] is not None:
        age = (datetime.now(timezone.utc) - row["position_timestamp"]).total_seconds()
    return Tren(**row, age_seconds=None if age is None else round(age, 1),
                is_recent=age is not None and age <= MAX_POSITION_AGE_SECONDS)


def latest_position(conn, vehicle_id: str) -> Optional[dict]:
    """Ultima posicion guardada de un tren, o None si nunca se ha visto."""
    with conn.cursor() as cur:
        cur.execute(f"""
            SELECT {TRAIN_COLUMNS} FROM train_positions
            WHERE vehicle_id = %s
            ORDER BY position_timestamp DESC NULLS LAST
            LIMIT 1""", (vehicle_id,))
        return cur.fetchone()


# =============================================================================
# 5. ENDPOINTS
# =============================================================================
@app.get("/getAlertas", response_model=ListaAlertas, tags=["Alertas"],
         summary="Alertas registradas, de la mas reciente a la mas antigua")
def get_alertas(
    limit: int = Query(50, ge=1, le=500, description="Numero maximo de alertas"),
    category: Optional[Category] = Query(None, description="Filtrar por categoria"),
    conn=Depends(get_conn),
):
    sql = """SELECT id, vehicle_id_1, vehicle_id_2, trip_id_1, trip_id_2,
                    latitude_1, longitude_1, latitude_2, longitude_2,
                    distance_meters, threshold_meters, category, direction_source,
                    position_timestamp, captured_at
             FROM proximity_alerts"""
    params: list = []
    if category is not None:
        sql += " WHERE category = %s"
        params.append(category)
    sql += " ORDER BY captured_at DESC, id DESC LIMIT %s"
    params.append(limit)

    with conn.cursor() as cur:
        cur.execute(sql, params)
        rows = cur.fetchall()
    return ListaAlertas(count=len(rows), alerts=[Alerta(**r) for r in rows])


@app.get("/getTren/{id}", response_model=Tren, tags=["Trenes"],
         summary="Datos y posicion mas reciente de un tren",
         responses={404: {"description": "Tren no encontrado"}})
def get_tren(
    id: str = Path(..., min_length=1, max_length=20, description="Numero de tren, p. ej. 05170"),
    conn=Depends(get_conn),
):
    row = latest_position(conn, id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"No hay datos del tren {id}")
    return to_tren(row)


@app.get("/getDistancia/{trenId1}/{trenId2}", response_model=Distancia, tags=["Trenes"],
         summary="Distancia actual (metros) entre las ultimas posiciones de dos trenes",
         responses={400: {"description": "Los dos ids son el mismo tren"},
                    404: {"description": "Alguno de los trenes no existe"},
                    409: {"description": "Alguna posicion no es reciente"}})
def get_distancia(
    trenId1: str = Path(..., min_length=1, max_length=20),
    trenId2: str = Path(..., min_length=1, max_length=20),
    conn=Depends(get_conn),
):
    if trenId1 == trenId2:
        raise HTTPException(status_code=400, detail="Hay que indicar dos trenes distintos")

    trenes = []
    for vid in (trenId1, trenId2):
        row = latest_position(conn, vid)
        if row is None:
            raise HTTPException(status_code=404, detail=f"No hay datos del tren {vid}")
        tren = to_tren(row)
        if not tren.is_recent:
            raise HTTPException(
                status_code=409,
                detail=(f"La ultima posicion del tren {vid} no es reciente "
                        f"({tren.age_seconds} s; maximo {MAX_POSITION_AGE_SECONDS} s)"))
        trenes.append(tren)

    t1, t2 = trenes
    d = haversine_meters(t1.latitude, t1.longitude, t2.latitude, t2.longitude)
    gap = None
    if t1.position_timestamp and t2.position_timestamp:
        gap = abs((t1.position_timestamp - t2.position_timestamp).total_seconds())
    return Distancia(
        vehicle_id_1=trenId1, vehicle_id_2=trenId2,
        distance_meters=round(d, 1),
        threshold_meters=ALERT_DISTANCE_METERS,
        below_threshold=d < ALERT_DISTANCE_METERS,
        position_1=t1, position_2=t2,
        time_gap_seconds=gap,
    )


@app.get("/getTrenes", response_model=ListaTrenes, tags=["Trenes"],
         summary="Ultima posicion de todos los trenes vistos recientemente (para el mapa)")
def get_trenes(
    max_age_seconds: int = Query(MAX_POSITION_AGE_SECONDS, ge=1, le=86400,
                                 description="Antiguedad maxima de la posicion"),
    conn=Depends(get_conn),
):
    with conn.cursor() as cur:
        # DISTINCT ON (vehicle_id): una fila por tren, la primera segun el ORDER BY
        # (es decir, la mas reciente). Exclusivo de PostgreSQL.
        cur.execute(f"""
            SELECT DISTINCT ON (vehicle_id) {TRAIN_COLUMNS}
            FROM train_positions
            WHERE position_timestamp >= NOW() - make_interval(secs => %s)
            ORDER BY vehicle_id, position_timestamp DESC""", (max_age_seconds,))
        rows = cur.fetchall()
    return ListaTrenes(count=len(rows), max_age_seconds=max_age_seconds,
                       generated_at=datetime.now(timezone.utc),
                       trains=[to_tren(r) for r in rows])


@app.get("/health", response_model=Salud, tags=["Sistema"],
         summary="Estado del servicio (lo usa Docker y el frontend)")
def health():
    try:
        with psycopg.connect(**DB_PARAMS, autocommit=True) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT max(position_timestamp) FROM train_positions")
                latest = cur.fetchone()[0]
        return Salud(status="ok", database=True, latest_position_at=latest)
    except psycopg.Error:
        return Salud(status="degraded", database=False, latest_position_at=None)