"""Todo lo relacionado con la base de datos PostgreSQL (conexion y guardado)"""
import os
import time
import psycopg                                                      #Libreria para hablar con PostgreSQL
from psycopg.types.json import Jsonb                                #Para guardar un dict de Python en una columna JSONB


"""1. Conectar con la base de datos usando variables de entorno (nunca credenciales en el codigo)"""
def conectar(intentos=10, espera_segundos=3):
    for intento in range(1, intentos + 1):
        try:
            conexion = psycopg.connect(
                host=os.environ["DB_HOST"],
                port=os.getenv("DB_PORT", "5432"),
                dbname=os.environ["DB_NAME"],
                user=os.environ["DB_USER"],
                password=os.environ["DB_PASSWORD"],
            )
            print("Conectado a la base de datos")
            return conexion
        except psycopg.OperationalError as error:                   #La BD aun no esta lista o no se alcanza
            print(f"BD no disponible (intento {intento}/{intentos}): {error}")
            time.sleep(espera_segundos)
    raise RuntimeError("No se pudo conectar a la base de datos")


"""2. Si la conexion se rompio, abrir una nueva; si sigue viva, deshacer la transaccion a medias"""
def reconectar(conexion):
    if conexion is None or conexion.closed:
        return conectar()
    try:
        conexion.rollback()
        return conexion
    except psycopg.Error:
        return conectar()


"""3. Guardar las posiciones y alertas de una lectura (todo o nada, en una transaccion)"""
def guardar_lectura(conexion, posiciones, alertas):
    with conexion.transaction():                                    #Si algo falla a mitad, no se guarda nada de esta lectura
        with conexion.cursor() as cur:
            nuevas_pos = 0
            for p in posiciones:
                cur.execute(
                    """
                    INSERT INTO train_positions
                        (vehicle_id, trip_id, route_id, stop_id, current_status,
                         latitude, longitude, position_timestamp, received_at, raw_payload)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (vehicle_id, position_timestamp) DO NOTHING
                    """,
                    (p["vehicle_id"], p["trip_id"], p["route_id"], p["stop_id"], p["current_status"],
                     p["latitude"], p["longitude"], p["position_timestamp"], p["received_at"],
                     Jsonb(p["raw_payload"])),
                )
                nuevas_pos += cur.rowcount                          #rowcount = 1 si se inserto, 0 si ya existia (ON CONFLICT)

            nuevas_alertas = 0
            for a in alertas:
                cur.execute(
                    """
                    INSERT INTO train_alerts
                        (vehicle_id_a, trip_id_a, latitude_a, longitude_a,
                         vehicle_id_b, trip_id_b, latitude_b, longitude_b,
                         distance_meters, threshold_meters, position_timestamp, received_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (vehicle_id_a, vehicle_id_b, position_timestamp) DO NOTHING
                    """,
                    (a["vehicle_id_a"], a["trip_id_a"], a["lat_a"], a["lon_a"],
                     a["vehicle_id_b"], a["trip_id_b"], a["lat_b"], a["lon_b"],
                     a["distancia_m"], a["umbral_m"], a["position_timestamp"], a["received_at"]),
                )
                nuevas_alertas += cur.rowcount

    return nuevas_pos, nuevas_alertas
