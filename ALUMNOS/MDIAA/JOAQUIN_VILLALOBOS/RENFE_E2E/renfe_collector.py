from datetime import datetime, timezone                             #Se usa para el manejo de fechas y horas
import json                                                         #Para leer el fichero JSON de ejemplo (modo sin conexion)
import os                                                           #Para leer variables de entorno
import time                                                         #Para esperar entre una lectura y la siguiente
import requests                                                     #Carga libreria que sabe hablar con HTTP
from geo import distancia_metros                                    #Haversine (en geo.py, compartido con la API)

URL = "https://gtfsrt.renfe.com/vehicle_positions_LD.json"          #URL a la que le quiero pegar
MISMO_PUNTO_M = 1                                                   #Por debajo de 1 m consideramos que es el mismo tren fisico (doble composicion, cambio de numero...) -> no se alerta

"""Configuracion por variables de entorno (con valor por defecto si no se definen)"""
UMBRAL_METROS = float(os.getenv("ALERT_DISTANCE_METERS", "1000"))           #Umbral de alerta en metros
INTERVALO_SEGUNDOS = max(15, int(os.getenv("POLL_INTERVAL_SECONDS", "15"))) #Cada cuanto se consulta. Nunca menos de 15 s (Renfe actualiza cada ~15 s)
UNA_SOLA_VEZ = os.getenv("RUN_ONCE", "false").lower() == "true"             #true -> hace una lectura y termina (util para probar)
FICHERO_EJEMPLO = os.getenv("RENFE_SAMPLE_FILE")                            #Si se define, se lee este fichero local en vez de la URL (desarrollo sin conexion)
MAPA_SALIDA = os.getenv("MAP_OUTPUT", "output/mapa.html")                   #Donde se genera el mapa. Vacio -> no se genera
USAR_DB = bool(os.getenv("DB_HOST"))                                        #Solo se guarda en SQL si hay una base de datos configurada


"""0. Funcion para limpiar y validar UN tren"""
def estructurar_tren(tren, hora_posicion, hora_recepcion):
    v = tren.get("vehicle", {})                                     #Si no viene "vehicle", uso un dict vacio para que los .get siguientes no exploten
    posicion = v.get("position", {})

    vehicle_id = v.get("vehicle", {}).get("id")
    latitud = posicion.get("latitude")
    longitud = posicion.get("longitude")

    # --- 1. ¿Viene el dato? (imprescindibles: id, latitud, longitud) ---
    if vehicle_id is None or latitud is None or longitud is None:
        return None

    # --- 2. ¿Es un dato valido? ---
    if not isinstance(latitud, (int, float)) or not isinstance(longitud, (int, float)):   #Tiene que ser un numero, no un texto
        return None
    if not (-90 <= latitud <= 90):                                  #Rango valido de latitud en el planeta
        return None
    if not (-180 <= longitud <= 180):                               #Rango valido de longitud en el planeta
        return None

    return {
        "vehicle_id": vehicle_id,
        "trip_id": v.get("trip", {}).get("tripId"),                 #Opcional
        "route_id": None,                                           #No viene en el feed -> vacio (y se documenta)
        "latitude": latitud,
        "longitude": longitud,
        "stop_id": v.get("stopId"),                                 #Opcional: hay trenes que no lo traen
        "current_status": v.get("currentStatus"),                   #Opcional
        "position_timestamp": hora_posicion,
        "received_at": hora_recepcion,
        "raw_payload": tren,                                        #El tren tal cual vino, para guardarlo en SQL (columna JSONB)
    }


"""0c. Funcion para obtener el JSON (de la URL o del fichero de ejemplo) controlando errores"""
def obtener_datos():
    if FICHERO_EJEMPLO:                                                         #Modo sin conexion
        with open(FICHERO_EJEMPLO, encoding="utf-8") as f:
            return json.load(f)

    try:
        respuesta = requests.get(URL, timeout=10)                               #Peticion 'get' con timeout para no esperar para siempre
        respuesta.raise_for_status()                                            #Si Renfe responde 4xx/5xx (404, 500...) lanza un error
        return respuesta.json()                                                 #Texto JSON -> diccionario
    except requests.RequestException as error:                                  #Sin conexion, timeout, error HTTP...
        print(f"ERROR al consultar la API: {error}")
    except ValueError:                                                          #La respuesta no es un JSON valido
        print("ERROR: la respuesta no es un JSON valido")
    return None


"""1. Convertir el JSON en una lista de trenes limpios (sin invalidos ni duplicados)"""
def estructurar_lectura(datos, hora_recepcion):
    trenes = datos["entity"]                                                                        #Key para tener todos los trenes
    timestamp = datos.get("header", {}).get("timestamp")
    hora_posicion = datetime.fromtimestamp(int(timestamp), tz=timezone.utc) if timestamp else None  #Hora del "pantallazo" de Renfe (puede no venir)

    posiciones = []                                                 #Coleccion donde se guardaran todos los trenes validos
    descartados = 0                                                 #Contador de trenes descartados por datos incompletos o invalidos
    duplicados = 0                                                  #Contador de trenes repetidos en el feed
    vistos = set()                                                  #vehicle_id que ya hemos guardado (un set no admite repetidos y busca muy rapido)

    for tren in trenes:
        registro = estructurar_tren(tren, hora_posicion, hora_recepcion)
        if registro is None:
            descartados += 1
        elif registro["vehicle_id"] in vistos:                      #El feed repite el mismo tren con distinto tripId -> nos quedamos solo con el primero
            duplicados += 1
        else:
            vistos.add(registro["vehicle_id"])
            posiciones.append(registro)

    print(f"{len(trenes)} leídos, {len(posiciones)} válidos, {descartados} descartados, {duplicados} duplicados")
    return posiciones


"""2. Comparar cada par de trenes UNA sola vez y generar alertas"""
def calcular_alertas(posiciones):
    alertas = []
    mismo_punto = 0                                                 #Contador de pares ignorados por estar en el mismo punto

    for i in range(len(posiciones)):
        for j in range(i + 1, len(posiciones)):                     #j empieza en i+1: nunca A-A y nunca B-A si ya hicimos A-B
            tren_a = posiciones[i]
            tren_b = posiciones[j]

            if tren_a["vehicle_id"] == tren_b["vehicle_id"]:        #Defensa extra: mismo vehiculo en dos filas -> no se compara
                continue

            distancia = distancia_metros(
                tren_a["latitude"], tren_a["longitude"],
                tren_b["latitude"], tren_b["longitude"],
            )

            if distancia < MISMO_PUNTO_M:                           #Supuesto: trenes en el mismo punto = mismo tren fisico -> se ignoran
                mismo_punto += 1
                continue

            if distancia < UMBRAL_METROS:                           #Estrictamente menor, como pide el enunciado
                if tren_a["vehicle_id"] > tren_b["vehicle_id"]:     #Orden fijo (el id menor siempre en "a") para reconocer la misma alerta en lecturas distintas
                    tren_a, tren_b = tren_b, tren_a
                alertas.append({
                    "vehicle_id_a": tren_a["vehicle_id"],
                    "trip_id_a": tren_a["trip_id"],
                    "lat_a": tren_a["latitude"],
                    "lon_a": tren_a["longitude"],
                    "vehicle_id_b": tren_b["vehicle_id"],
                    "trip_id_b": tren_b["trip_id"],
                    "lat_b": tren_b["latitude"],
                    "lon_b": tren_b["longitude"],
                    "distancia_m": round(distancia, 1),
                    "umbral_m": UMBRAL_METROS,
                    "position_timestamp": tren_a["position_timestamp"],
                    "received_at": tren_a["received_at"],
                })

    print(f"{len(alertas)} alertas con umbral {UMBRAL_METROS} m ({mismo_punto} pares ignorados por estar en el mismo punto)")
    for alerta in alertas:
        print(f"ALERTA  {alerta['vehicle_id_a']} <-> {alerta['vehicle_id_b']}  {alerta['distancia_m']} m")
    return alertas


"""3. Una lectura completa: descargar -> limpiar -> alertas -> guardar en SQL -> mapa"""
def procesar_lectura(conexion):
    datos = obtener_datos()
    hora_recepcion = datetime.now(timezone.utc)                     #Momento en que mi script recibe la respuesta

    if not datos or not datos.get("entity"):                        #Respuesta vacia, error o sin trenes
        print("No hay trenes en la respuesta. Se reintenta en la siguiente lectura.")
        return

    posiciones = estructurar_lectura(datos, hora_recepcion)
    alertas = calcular_alertas(posiciones)

    if conexion is not None:
        import db
        nuevas_pos, nuevas_alertas = db.guardar_lectura(conexion, posiciones, alertas)
        print(f"SQL: {nuevas_pos} posiciones y {nuevas_alertas} alertas nuevas guardadas")

    if MAPA_SALIDA:
        import mapa
        mapa.generar_mapa(posiciones, alertas, UMBRAL_METROS, MAPA_SALIDA)
        print(f"Mapa actualizado: {MAPA_SALIDA}")


"""4. Programa principal: repetir la lectura cada INTERVALO_SEGUNDOS"""
def main():
    print(f"Fuente: {FICHERO_EJEMPLO or URL} | Umbral: {UMBRAL_METROS} m | Intervalo: {INTERVALO_SEGUNDOS} s | SQL: {'sí' if USAR_DB else 'no'}")

    conexion = None
    if USAR_DB:
        import db                                                   #Solo se importa si hay base de datos (asi en local funciona sin instalar psycopg)
        conexion = db.conectar()

    while True:
        print(f"\n--- Lectura {datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S} UTC ---")
        try:
            procesar_lectura(conexion)
        except Exception as error:                                  #Que un fallo puntual (BD caida, dato raro...) no tumbe el colector
            print(f"ERROR en la lectura: {error}")
            if USAR_DB:
                import db
                conexion = db.reconectar(conexion)

        if UNA_SOLA_VEZ:
            break
        time.sleep(INTERVALO_SEGUNDOS)


if __name__ == "__main__":                                          #Solo se ejecuta si lanzas este fichero directamente (no si otro lo importa)
    main()
