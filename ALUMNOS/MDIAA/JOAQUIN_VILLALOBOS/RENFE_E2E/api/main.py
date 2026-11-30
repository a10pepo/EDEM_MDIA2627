"""Backend FastAPI (Fase 5): lee la base de datos que llena el colector y expone una API para el frontend.
Solo LEE: nunca escribe en la BD. Documentacion interactiva (Swagger) en /docs"""
import os
from contextlib import asynccontextmanager
from datetime import datetime

import psycopg                                                      #Libreria para hablar con PostgreSQL
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse, RedirectResponse
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row                                   #Cada fila llega como dict {"columna": valor} en vez de tupla
from psycopg_pool import ConnectionPool, PoolTimeout                #Pool: reutiliza conexiones en vez de abrir una por peticion
from pydantic import BaseModel, Field

from geo import distancia_metros, es_alerta                         #Haversine y regla de alerta, los mismos que usa el colector

"""Configuracion por variables de entorno (nunca credenciales en el codigo)"""
UMBRAL_METROS = float(os.getenv("ALERT_DISTANCE_METERS", "1000"))           #Mismo umbral que el colector
RECIENTE_SEGUNDOS = int(os.getenv("FRESHNESS_SECONDS", "120"))              #Una posicion es "reciente" si tiene menos de esto

pool = ConnectionPool(
    make_conninfo(
        host=os.environ["DB_HOST"],
        port=os.getenv("DB_PORT", "5432"),
        dbname=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        options="-c timezone=UTC",                                  #Todas las fechas salen en UTC
    ),
    min_size=1,
    max_size=5,
    timeout=5,                                                      #Si en 5 s no hay conexion -> PoolTimeout -> respondemos 503
    open=False,                                                     #Se abre al arrancar la app (lifespan)
    kwargs={"row_factory": dict_row},
)


@asynccontextmanager
async def lifespan(app):
    pool.open(wait=False)                                           #wait=False: la API arranca aunque la BD aun no responda (dara 503 hasta entonces)
    yield
    pool.close()


app = FastAPI(
    title="RENFE — Proximidad entre trenes",
    description="API de solo lectura sobre las posiciones y alertas que guarda el colector. "
                "Datos operativos orientativos: **no** es un sistema de seguridad ferroviaria.",
    version="1.0.0",
    lifespan=lifespan,
)


"""Si la BD falla, respondemos 503 con un mensaje claro (nunca un 500 con la traza)"""
@app.exception_handler(psycopg.Error)
@app.exception_handler(PoolTimeout)
async def bd_no_disponible(request: Request, error: Exception):
    print(f"ERROR de base de datos en {request.url.path}: {error}")
    return JSONResponse(status_code=503, content={"detail": "Base de datos no disponible"})


def consultar(sql, parametros=()):
    with pool.connection() as conexion:
        return conexion.execute(sql, parametros).fetchall()


# ---------------------------------------------------------------- Modelos (validan y documentan las respuestas)

class Posicion(BaseModel):
    vehicle_id: str = Field(description="Número de tren")
    trip_id: str | None
    stop_id: str | None = Field(description="Parada actual o próxima")
    current_status: str | None
    latitude: float
    longitude: float
    position_timestamp: datetime | None = Field(description="Hora del feed de Renfe (UTC)")
    received_at: datetime = Field(description="Hora en que el colector recibió la lectura (UTC)")


class Tren(Posicion):
    age_seconds: float = Field(description="Segundos desde received_at")
    is_recent: bool = Field(description="age_seconds <= FRESHNESS_SECONDS")


class TrenMapa(Posicion):
    alerting: bool = Field(description="Está en alguna alerta de la última lectura")


class Posiciones(BaseModel):
    last_received_at: datetime | None = Field(description="Última lectura guardada (aunque sea antigua)")
    freshness_seconds: int
    threshold_meters: float
    count: int
    trains: list[TrenMapa]


class Alerta(BaseModel):
    id: int
    vehicle_id_a: str
    trip_id_a: str | None
    latitude_a: float
    longitude_a: float
    vehicle_id_b: str
    trip_id_b: str | None
    latitude_b: float
    longitude_b: float
    distance_meters: float
    threshold_meters: float
    position_timestamp: datetime | None
    received_at: datetime


class Distancia(BaseModel):
    distance_meters: float
    threshold_meters: float
    would_alert: bool = Field(description="Misma regla que el colector: distancia < umbral (estrictamente) y no es el mismo punto (< 1 m)")
    train_1: Tren
    train_2: Tren


class Salud(BaseModel):
    db: str
    last_received_at: datetime | None
    data_recent: bool


# ---------------------------------------------------------------- Consultas

COLUMNAS_POSICION = """vehicle_id, trip_id, stop_id, current_status, latitude, longitude,
                       position_timestamp, received_at"""


def ultima_posicion(vehicle_id):
    filas = consultar(
        f"""SELECT {COLUMNAS_POSICION}, EXTRACT(EPOCH FROM now() - received_at)::float AS age_seconds
            FROM train_positions
            WHERE vehicle_id = %s
            ORDER BY received_at DESC
            LIMIT 1""",                                             #Usa el indice (vehicle_id, received_at DESC)
        (vehicle_id,),
    )
    if not filas:
        return None
    fila = filas[0]
    return Tren(**fila, is_recent=fila["age_seconds"] <= RECIENTE_SEGUNDOS)


def ultima_lectura():
    return consultar("SELECT max(received_at) AS m FROM train_positions")[0]["m"]


# ---------------------------------------------------------------- Endpoints

@app.get("/", include_in_schema=False)
def inicio():
    return RedirectResponse("/docs")


@app.get("/getAlertas", response_model=list[Alerta], summary="Alertas registradas, de más recientes a más antiguas")
def get_alertas(
    limit: int = Query(50, ge=1, le=500, description="Máximo de alertas a devolver"),
    desde: datetime | None = Query(None, description="Solo alertas recibidas a partir de esta fecha (ISO 8601; sin zona horaria se entiende UTC)"),
):
    filtro = "WHERE received_at >= %s" if desde else ""
    parametros = (desde, limit) if desde else (limit,)
    return consultar(
        f"""SELECT id, vehicle_id_a, trip_id_a, latitude_a, longitude_a,
                   vehicle_id_b, trip_id_b, latitude_b, longitude_b,
                   distance_meters, threshold_meters, position_timestamp, received_at
            FROM train_alerts
            {filtro}
            ORDER BY received_at DESC, distance_meters ASC
            LIMIT %s""",
        parametros,
    )


@app.get("/getTren/{id}", response_model=Tren, summary="Posición más reciente de un tren",
         responses={404: {"description": "El tren no existe"}})
def get_tren(id: str):
    tren = ultima_posicion(id)
    if tren is None:
        raise HTTPException(404, f"No hay ningún tren con id {id}")
    return tren


@app.get("/getDistancia/{trenId1}/{trenId2}", response_model=Distancia,
         summary="Distancia actual en metros entre dos trenes",
         responses={404: {"description": "Algún tren no existe"},
                    409: {"description": "Alguna posición no es reciente"},
                    422: {"description": "Los dos ids son el mismo tren"}})
def get_distancia(trenId1: str, trenId2: str):
    if trenId1 == trenId2:                                          #Un tren nunca se compara consigo mismo
        raise HTTPException(422, "Los dos trenes deben ser distintos")

    trenes = []
    for vehicle_id in (trenId1, trenId2):
        tren = ultima_posicion(vehicle_id)
        if tren is None:
            raise HTTPException(404, f"No hay ningún tren con id {vehicle_id}")
        if not tren.is_recent:
            raise HTTPException(409, f"La última posición del tren {vehicle_id} tiene {tren.age_seconds:.0f} s "
                                     f"(máximo {RECIENTE_SEGUNDOS} s): no se puede calcular una distancia actual")
        trenes.append(tren)

    tren_1, tren_2 = trenes
    distancia = distancia_metros(tren_1.latitude, tren_1.longitude, tren_2.latitude, tren_2.longitude)
    return Distancia(
        distance_meters=round(distancia, 1),
        threshold_meters=UMBRAL_METROS,
        would_alert=es_alerta(distancia, UMBRAL_METROS),
        train_1=tren_1,
        train_2=tren_2,
    )


@app.get("/getPosiciones", response_model=Posiciones, summary="Última posición de cada tren reciente (para el mapa)")
def get_posiciones():
    ultima = ultima_lectura()

    trenes = consultar(
        f"""SELECT DISTINCT ON (vehicle_id) {COLUMNAS_POSICION}
            FROM train_positions
            WHERE received_at > now() - make_interval(secs => %s)
            ORDER BY vehicle_id, received_at DESC""",               #DISTINCT ON: una fila por tren, la mas reciente
        (RECIENTE_SEGUNDOS,),
    )

    en_alerta = set()                                               #Trenes que aparecen en alguna alerta de la ultima lectura
    if ultima is not None:
        for fila in consultar("SELECT vehicle_id_a, vehicle_id_b FROM train_alerts WHERE received_at = %s", (ultima,)):
            en_alerta.update((fila["vehicle_id_a"], fila["vehicle_id_b"]))

    return Posiciones(
        last_received_at=ultima,
        freshness_seconds=RECIENTE_SEGUNDOS,
        threshold_meters=UMBRAL_METROS,
        count=len(trenes),
        trains=[TrenMapa(**t, alerting=t["vehicle_id"] in en_alerta) for t in trenes],
    )


@app.get("/health", response_model=Salud, summary="Estado de la API y de los datos",
         responses={503: {"description": "Base de datos no disponible"}})
def health():
    ultima = ultima_lectura()
    reciente = consultar("SELECT %s::timestamptz > now() - make_interval(secs => %s) AS r",
                         (ultima, RECIENTE_SEGUNDOS))[0]["r"] if ultima else False
    return Salud(db="ok", last_received_at=ultima, data_recent=bool(reciente))
