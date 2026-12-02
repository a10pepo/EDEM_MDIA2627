# =============================================================================
# renfe_collector.py  ←  IL FILE DA AVVIARE:  py .\collector\renfe_collector.py
#
# Ogni 15 secondi scarica la posizione dei treni Renfe, scarta i dati non
# validi, segnala i treni troppo vicini e salva tutto in Postgres.
#
# ATTENZIONE: le posizioni sono INDICATIVE (ritardi, errore GPS). Questo
# programma è un esercizio: NON è un sistema di sicurezza ferroviaria.
#
# Tutto il codice è in questo file, diviso in sezioni, una per compito:
#   1. CONFIGURAZIONE  → impostazioni lette dalle variabili d'ambiente
#   2. GEO             → calcolare la distanza tra due punti
#   3. API RENFE       → scaricare i dati da Renfe (o leggerli da un file)
#   4. PARSER          → estrarre i campi e validare i treni
#   5. AVVISI          → trovare i treni vicini e spiegare perché
#   6. DATABASE        → collegarsi a Postgres (riprovando) e salvare
#   7. CICLO           → un giro completo e il programma principale
#
# Le variabili d'ambiente sono descritte in .env.example (cartella RENFE).
# =============================================================================
import json                                 # per leggere il JSON da un file (modalità offline)
import logging                              # per scrivere i messaggi con ora e livello (INFO, WARNING...)
import math                                 # funzioni matematiche (seno, coseno, radice...)
import os                                   # per leggere le variabili d'ambiente
import signal                               # per chiudersi bene con "docker stop"
import sys                                # per chiudere il programma in caso di errore di configurazione
import time                                 # per mettere in pausa il programma (sleep)
from collections import Counter             # un dizionario che CONTA (usato per i treni scartati)
from dataclasses import dataclass           # per creare un "contenitore" di impostazioni
from datetime import datetime, timezone     # per sapere l'ora attuale e convertire gli orari

import psycopg   # la libreria per parlare con PostgreSQL
import requests  # per scaricare dati da internet

# "logger" è l'oggetto con cui scriviamo i messaggi. Al posto di print() usiamo:
#   logger.debug(...)    dettagli (ogni singolo treno): si vedono solo con LOG_LEVEL=DEBUG
#   logger.info(...)     messaggi normali (riepilogo di ogni giro)
#   logger.warning(...)  qualcosa da guardare (avvisi di prossimità, dati strani)
#   logger.error(...)    qualcosa è andato storto (API o DB non raggiungibili)
logger = logging.getLogger("renfe_collector")


# =============================================================================
# 1. CONFIGURAZIONE
# Le impostazioni FISSE stanno qui sotto come costanti (MAIUSCOLO).
# Quelle che l'utente può cambiare arrivano dalle VARIABILI D'AMBIENTE e
# vengono raccolte da load_settings() in un oggetto "Settings".
# =============================================================================

# --- Costanti -----------------------------------------------------------------
URL = "https://tiempo-real.largorecorrido.renfe.com/renfe-visor/flotaLD.json"
HTTP_TIMEOUT_SECONDS = 10           # se Renfe non risponde entro 10 s, rinunciamo a questo giro
MIN_POLL_INTERVAL_SECONDS = 15      # Renfe aggiorna ogni ~15 s: più veloce non serve
MAX_RECONNECT_WAIT_SECONDS = 30     # attesa massima tra due tentativi di collegamento al DB
EARTH_RADIUS_METERS = 6371000       # raggio della Terra in metri
LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR")


# Errore "nostro" per una configurazione sbagliata: il messaggio spiega cosa correggere.
class ConfigError(Exception):
    pass


# -----------------------------------------------------------------------------
# CLASSE: Settings
# Un contenitore con TUTTE le impostazioni. "@dataclass" scrive per noi il
# codice noioso: basta elencare i campi. Si usa così:  settings.alert_distance_m
# frozen=True = una volta creato non si può modificare (niente sorprese).
# -----------------------------------------------------------------------------
@dataclass(frozen=True)
class Settings:
    alert_distance_m: int           # avviso se due treni sono a MENO di questi metri
    poll_interval_s: int            # ogni quanti secondi facciamo un giro
    max_position_age_s: int         # posizioni più vecchie di così vengono scartate
    source_file: str | None         # se c'è, leggiamo i dati da questo file invece che dall'API
    log_level: str
    db_host: str
    db_port: int
    db_name: str
    db_user: str
    db_password: str


# -----------------------------------------------------------------------------
# FUNZIONE: read_int
# Legge dalle variabili d'ambiente un numero intero >= minimum.
# Se la variabile manca usa "default"; se il valore è sbagliato → ConfigError.
# -----------------------------------------------------------------------------
def read_int(environ, name, default, minimum):
    raw = environ.get(name, "").strip()
    if raw == "":
        return default
    try:
        value = int(raw)
    except ValueError:
        raise ConfigError(f"{name}={raw!r} non è un numero intero")
    if value < minimum:
        raise ConfigError(f"{name}={value} non valido: il minimo è {minimum}")
    return value


# -----------------------------------------------------------------------------
# FUNZIONE: load_settings
# Legge tutte le variabili d'ambiente e restituisce un oggetto Settings.
# "environ" di solito è os.environ; nei test gli passiamo un dizionario finto.
# -----------------------------------------------------------------------------
def load_settings(environ=os.environ):
    password = environ.get("DB_PASSWORD", "")
    if password == "":
        raise ConfigError(
            "manca DB_PASSWORD. In PowerShell:  $env:DB_PASSWORD = \"la_tua_password\""
        )

    log_level = environ.get("LOG_LEVEL", "INFO").strip().upper() or "INFO"
    if log_level not in LOG_LEVELS:
        raise ConfigError(f"LOG_LEVEL={log_level!r} non valido: usa uno tra {', '.join(LOG_LEVELS)}")

    return Settings(
        alert_distance_m=read_int(environ, "ALERT_DISTANCE_METERS", 500, minimum=1),
        poll_interval_s=read_int(environ, "POLL_INTERVAL_SECONDS", 15, minimum=MIN_POLL_INTERVAL_SECONDS),
        max_position_age_s=read_int(environ, "MAX_POSITION_AGE_SECONDS", 300, minimum=1),
        # "or None": una stringa vuota diventa None (= usa l'API vera)
        source_file=environ.get("SOURCE_FILE", "").strip() or None,
        log_level=log_level,
        db_host=environ.get("DB_HOST", "localhost"),
        db_port=read_int(environ, "DB_PORT", 5433, minimum=1),
        db_name=environ.get("DB_NAME", "renfe"),
        db_user=environ.get("DB_USER", "postgres"),
        db_password=password,
    )


# =============================================================================
# 2. GEO
# Calcoli geografici: la distanza in metri tra due punti sulla Terra.
# =============================================================================

# -----------------------------------------------------------------------------
# FUNZIONE: distance_meters
# Riceve le coordinate di due punti (lat1, lon1) e (lat2, lon2)
# e restituisce la distanza tra loro in METRI (formula di Haversine).
# -----------------------------------------------------------------------------
def distance_meters(lat1, lon1, lat2, lon2):
    # Passo 1: seno e coseno di Python vogliono i RADIANTI, non i gradi.
    lat1_rad = math.radians(lat1)
    lat2_rad = math.radians(lat2)
    delta_lat = math.radians(lat2 - lat1)
    delta_lon = math.radians(lon2 - lon1)

    # Passo 2: formula di Haversine → l'ANGOLO tra i due punti visto dal centro della Terra.
    a = math.sin(delta_lat / 2) ** 2 + math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(delta_lon / 2) ** 2
    c = 2 * math.asin(math.sqrt(a))

    # Passo 3: angolo x raggio della Terra = distanza in metri lungo la superficie.
    return EARTH_RADIUS_METERS * c


# =============================================================================
# 3. API RENFE
# Scarica i dati dall'API di Renfe, oppure li legge da un file (SOURCE_FILE).
# Qualsiasi problema diventa un FetchError con un messaggio chiaro: il ciclo
# principale lo scrive nel log e riprova al giro dopo, SENZA chiudersi.
# =============================================================================

class FetchError(Exception):
    pass


# -----------------------------------------------------------------------------
# FUNZIONE: fetch_trains_data
# Restituisce DUE valori:
#   - data:        il dizionario con i dati ("fechaActualizacion" e "trenes")
#   - received_at: il momento in cui li abbiamo ricevuti (ora UTC)
# -----------------------------------------------------------------------------
def fetch_trains_data(settings):
    if settings.source_file:
        data = read_source_file(settings.source_file)
    else:
        data = download_json(URL)

    received_at = datetime.now(timezone.utc)

    # Controllo della FORMA dei dati: ci aspettiamo {"trenes": [ ... ]}.
    if not isinstance(data, dict) or not isinstance(data.get("trenes"), list):
        raise FetchError("risposta senza la lista 'trenes': il formato di Renfe è cambiato?")

    return data, received_at


# -----------------------------------------------------------------------------
# FUNZIONE: download_json
# Scarica un URL e lo trasforma in dizionario. Errori → FetchError.
# -----------------------------------------------------------------------------
def download_json(url):
    try:
        # timeout: senza, se Renfe non risponde il programma resterebbe bloccato per sempre.
        response = requests.get(url, timeout=HTTP_TIMEOUT_SECONDS)
        # raise_for_status(): se il server risponde con un errore (404, 500...) solleva un'eccezione.
        response.raise_for_status()
        return response.json()
    except requests.Timeout:
        raise FetchError(f"Renfe non ha risposto entro {HTTP_TIMEOUT_SECONDS} s")
    except requests.HTTPError as error:
        raise FetchError(f"Renfe ha risposto con un errore HTTP {error.response.status_code}")
    except requests.JSONDecodeError:
        # response.json() fallisce se il testo non è JSON valido.
        # DEVE stare prima di RequestException: per requests è anche un errore "di rete".
        raise FetchError("la risposta di Renfe non è un JSON valido")
    except requests.RequestException as error:
        # tutti gli altri problemi di rete (niente internet, DNS...)
        raise FetchError(f"errore di rete: {error}")


# -----------------------------------------------------------------------------
# FUNZIONE: read_source_file
# Modalità OFFLINE: legge un JSON salvato su disco (es. data/flotaLD_sample.json).
# -----------------------------------------------------------------------------
def read_source_file(path):
    try:
        with open(path, encoding="utf-8") as file:
            return json.load(file)
    except OSError as error:
        raise FetchError(f"impossibile leggere SOURCE_FILE {path!r}: {error}")
    except ValueError:
        raise FetchError(f"SOURCE_FILE {path!r} non è un JSON valido")


# =============================================================================
# 4. PARSER
# Trasforma i dati "grezzi" di Renfe in una lista di treni puliti e validi.
# =============================================================================

# -----------------------------------------------------------------------------
# FUNZIONE: split_units
# Il campo "mat" (matricola) può contenere PIÙ UNITÀ separate da virgola:
# "121001,121017" = due treni agganciati che viaggiano insieme.
# Restituisce la lista delle unità, es. ["121001", "121017"].
# -----------------------------------------------------------------------------
def split_units(mat):
    return [unit.strip() for unit in str(mat).split(",") if unit.strip()]


# -----------------------------------------------------------------------------
# FUNZIONE: is_number
# True se il valore è un numero vero (int o float). bool è escluso perché in
# Python True/False sono "numeri" (1 e 0), ma una coordinata True non ha senso.
# -----------------------------------------------------------------------------
def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


# -----------------------------------------------------------------------------
# FUNZIONE: build_record
# Trasforma UN treno di Renfe in un dizionario "pulito" con i nostri nomi.
# Restituisce (record, None) se il treno è valido,
#          oppure (None, "motivo") se va scartato.
# -----------------------------------------------------------------------------
def build_record(train, received_at):
    mat = train.get("mat")
    if mat is None or str(mat).strip() == "":
        return None, "matricola mancante"

    latitude = train.get("latitud")
    longitude = train.get("longitud")
    if latitude is None or longitude is None:
        return None, "coordinate mancanti"
    if not is_number(latitude) or not is_number(longitude):
        return None, "coordinate non numeriche"
    # La latitudine esiste solo tra -90 e 90, la longitudine tra -180 e 180.
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        return None, "coordinate fuori range"

    # "time" = secondi dal 1/1/1970. Senza orario non sappiamo QUANDO il treno
    # era lì: non possiamo confrontarlo con gli altri.
    try:
        timestamp = int(train["time"])
    except (KeyError, TypeError, ValueError):
        return None, "orario mancante o non valido"

    origin = train.get("codOrigen")
    destination = train.get("codDestino")
    route = f"{origin}-{destination}" if origin is not None and destination is not None else None

    record = {
        "vehicle_id": str(mat).strip(),                 # matricola così come la dà Renfe
        "units": split_units(mat),                      # le singole unità del convoglio
        "latitude": latitude,
        "longitude": longitude,
        "route": route,                                 # origine-destinazione
        "trip_id": train.get("codComercial"),           # numero commerciale del servizio
        "position_time": datetime.fromtimestamp(timestamp, tz=timezone.utc),
        "received_at": received_at,
        "prev_station": train.get("codEstAnt"),         # stazione precedente
        "next_station": train.get("codEstSig"),         # stazione successiva
        "timestamp": timestamp,                         # stesso orario in secondi (per le sottrazioni)
    }
    return record, None


# -----------------------------------------------------------------------------
# FUNZIONE: parse_trains
# Riceve i dati di Renfe e restituisce DUE valori:
#   - positions: la lista dei treni BUONI
#   - discarded: un Counter {motivo: quanti treni scartati per quel motivo}
#
# Tre passaggi:
#   1. ogni treno da solo: campi mancanti o impossibili (build_record)
#   2. posizioni troppo VECCHIE rispetto alla più recente del feed
#   3. STESSO CONVOGLIO: due record che hanno almeno un'unità in comune sono
#      lo stesso treno fisico ("121001,121017" e "121001"). Teniamo solo il
#      più recente, altrimenti il treno verrebbe confrontato con se stesso.
# -----------------------------------------------------------------------------
def parse_trains(data, received_at, max_position_age_s):
    discarded = Counter()

    # --- Passaggio 1: validazione di ogni singolo treno ---
    candidates = []
    for train in data.get("trenes", []):
        record, reason = build_record(train, received_at)
        if reason is not None:
            logger.debug("Treno %s scartato: %s", train.get("mat"), reason)
            discarded[reason] += 1
        else:
            candidates.append(record)

    if not candidates:
        return [], discarded

    # --- Passaggio 2: posizioni troppo vecchie ---
    # Confrontiamo con la posizione PIÙ RECENTE del feed (non con l'ora del PC):
    # così funziona anche con un file salvato giorni fa (modalità offline).
    newest = max(record["timestamp"] for record in candidates)

    # --- Passaggio 3: stesso convoglio ---
    # Ordiniamo dal più recente al più vecchio: il primo che incontriamo è
    # quello da tenere, i successivi con unità già viste vengono scartati.
    candidates.sort(key=lambda record: record["timestamp"], reverse=True)
    positions = []
    seen_units = set()
    for record in candidates:
        age = newest - record["timestamp"]
        if age > max_position_age_s:
            logger.debug("Treno %s scartato: posizione vecchia di %d s", record["vehicle_id"], age)
            discarded["posizione troppo vecchia"] += 1
            continue

        # "&" tra due insiemi = le unità che stanno in ENTRAMBI
        if set(record["units"]) & seen_units:
            logger.debug("Treno %s scartato: stesso convoglio di un treno già letto", record["vehicle_id"])
            discarded["stesso convoglio (duplicato)"] += 1
            continue

        seen_units.update(record["units"])
        positions.append(record)

    return positions, discarded


# =============================================================================
# 5. AVVISI
# Trova le coppie di treni troppo vicini e spiega PERCHÉ sono vicini.
# =============================================================================

# -----------------------------------------------------------------------------
# FUNZIONE: classify_pair
# Prova a spiegare perché due treni sono vicini, usando la stazione
# precedente e successiva di ognuno. Restituisce una frase.
#
# ATTENZIONE: sono DEDUZIONI. Il feed non dice su che binario è un treno
# (la stima del binario arriverà nella Fase 7 del PLAN).
# -----------------------------------------------------------------------------
def classify_pair(train_a, train_b):
    a_prev = train_a["prev_station"]
    a_next = train_a["next_station"]
    b_prev = train_b["prev_station"]
    b_next = train_b["next_station"]

    if None in (a_prev, a_next, b_prev, b_next):
        return "dati delle stazioni mancanti, impossibile classificare"

    # FERMO in stazione = stazione precedente uguale alla successiva.
    # (In quel caso Renfe gli dà le coordinate della stazione, non quelle GPS.)
    a_stopped = a_prev == a_next
    b_stopped = b_prev == b_next

    # CASO 1: fermi entrambi nella STESSA stazione → per forza binari diversi.
    if a_stopped and b_stopped and a_prev == b_prev:
        return f"fermi entrambi in stazione {a_prev} (binari diversi, dedotto)"

    # CASO 2: STESSA DIREZIONE sullo stesso tratto: è il caso da controllare davvero.
    if a_prev == b_prev and a_next == b_next:
        return f"STESSA DIREZIONE sul tratto {a_prev}→{a_next} ← DA CONTROLLARE"

    # CASO 3: DIREZIONI OPPOSTE (uno va da X a Y, l'altro da Y a X).
    # Su una linea a DOPPIO binario si incrociano; su una linea a binario UNICO
    # sono sullo STESSO binario. Dal feed non possiamo saperlo.
    if a_prev == b_next and a_next == b_prev:
        return f"direzioni opposte tra {a_prev} e {a_next} (binario non determinabile)"

    # CASO 4: uno è fermo in una stazione e l'altro sta arrivando o partendo da lì.
    if a_stopped and a_prev in (b_prev, b_next):
        return f"treno {train_a['vehicle_id']} fermo in stazione {a_prev}, l'altro in arrivo/partenza"
    if b_stopped and b_prev in (a_prev, a_next):
        return f"treno {train_b['vehicle_id']} fermo in stazione {b_prev}, l'altro in arrivo/partenza"

    # CASO 5: hanno almeno una stazione in comune.
    common = {a_prev, a_next} & {b_prev, b_next}
    if common:
        station = sorted(common)[0]
        return f"vicino alla stazione {station} (uno in arrivo, l'altro in partenza)"

    # CASO 6: nessuna stazione in comune → tratti diversi che passano vicini.
    return "tratti diversi che passano vicini"


# -----------------------------------------------------------------------------
# FUNZIONE: find_alerts
# Confronta OGNI treno con OGNI altro treno (una volta sola per coppia, mai
# con se stesso) e restituisce gli avvisi: coppie a distanza STRETTAMENTE
# minore di threshold_m. Ogni avviso è un dizionario.
# -----------------------------------------------------------------------------
def find_alerts(positions, detected_at, threshold_m):
    alert_list = []

    # j parte da i + 1: niente treno con se stesso, niente coppia ripetuta (A-B e poi B-A).
    for i in range(len(positions)):
        for j in range(i + 1, len(positions)):
            train_a = positions[i]
            train_b = positions[j]

            distance = distance_meters(
                train_a["latitude"], train_a["longitude"],
                train_b["latitude"], train_b["longitude"],
            )

            # Avviso SOLO se la distanza è strettamente minore della soglia.
            if distance >= threshold_m:
                continue

            alert_list.append({
                "detected_at": detected_at,
                "vehicle_a": train_a["vehicle_id"],
                "vehicle_b": train_b["vehicle_id"],
                "lat_a": train_a["latitude"],
                "lon_a": train_a["longitude"],
                "lat_b": train_b["latitude"],
                "lon_b": train_b["longitude"],
                "position_time_a": train_a["position_time"],
                "position_time_b": train_b["position_time"],
                "distance_m": distance,
                "threshold_m": threshold_m,
                "reason": classify_pair(train_a, train_b),
                # Le due posizioni non sono sempre dello stesso istante: quanti secondi le separano?
                "seconds_apart": abs(train_a["timestamp"] - train_b["timestamp"]),
            })

    return alert_list


# =============================================================================
# 6. DATABASE
# Collegarsi (riprovando se serve), creare le tabelle, salvare.
# =============================================================================

# -----------------------------------------------------------------------------
# FUNZIONE: connect_db
# UN tentativo di collegamento. Se fallisce solleva psycopg.OperationalError.
# -----------------------------------------------------------------------------
def connect_db(settings):
    return psycopg.connect(
        host=settings.db_host,
        port=settings.db_port,
        dbname=settings.db_name,
        user=settings.db_user,
        password=settings.db_password,
        connect_timeout=5,  # se Postgres non risponde entro 5 s, il tentativo fallisce
    )


# -----------------------------------------------------------------------------
# FUNZIONE: connect_with_retry
# Riprova a collegarsi FINCHÉ non ci riesce, aspettando sempre di più tra un
# tentativo e l'altro (1, 2, 4, 8... fino a 30 s): si chiama "backoff".
# Così se Postgres è spento o si sta riavviando il collector NON si chiude.
# "sleep" è un parametro solo per i test (per non aspettare davvero).
# -----------------------------------------------------------------------------
def connect_with_retry(settings, sleep=time.sleep):
    wait = 1
    while True:
        try:
            conn = connect_db(settings)
            logger.info("Collegato al database '%s' su %s:%s", settings.db_name, settings.db_host, settings.db_port)
            return conn
        except psycopg.OperationalError as error:
            # OperationalError = Postgres spento, password sbagliata, database inesistente...
            first_line = str(error).strip().splitlines()[0] if str(error).strip() else "errore sconosciuto"
            logger.error("Database non raggiungibile (%s). Riprovo tra %d s", first_line, wait)
            sleep(wait)
            wait = min(wait * 2, MAX_RECONNECT_WAIT_SECONDS)


# -----------------------------------------------------------------------------
# FUNZIONE: create_tables
# Crea le tabelle SOLO se non esistono già ("IF NOT EXISTS") e aggiunge le
# colonne nuove alle tabelle create con una versione precedente del programma
# ("ADD COLUMN IF NOT EXISTS"): così i dati già salvati non si perdono.
# (Nella Fase 3 dello schema si occuperà db/init.sql.)
# -----------------------------------------------------------------------------
def create_tables(conn):
    with conn.cursor() as cur:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS train_positions (
                id             BIGSERIAL PRIMARY KEY,
                vehicle_id     TEXT NOT NULL,                 -- matricola (anche "121001,121017")
                trip_id        TEXT,                          -- numero commerciale del servizio
                route          TEXT,                          -- origine-destinazione
                latitude       DOUBLE PRECISION NOT NULL,
                longitude      DOUBLE PRECISION NOT NULL,
                prev_station   TEXT,
                next_station   TEXT,
                position_time  TIMESTAMPTZ,                   -- ora della posizione (da Renfe)
                received_at    TIMESTAMPTZ NOT NULL,          -- ora in cui l'abbiamo ricevuta
                -- Se Renfe non ha aggiornato un treno ci rimanda la STESSA posizione
                -- con lo STESSO orario: questa regola impedisce di salvarla due volte.
                UNIQUE (vehicle_id, position_time)
            )
        """)
        cur.execute("ALTER TABLE train_positions ADD COLUMN IF NOT EXISTS units TEXT[]")

        cur.execute("""
            CREATE TABLE IF NOT EXISTS alerts (
                id             BIGSERIAL PRIMARY KEY,
                detected_at    TIMESTAMPTZ NOT NULL,          -- quando l'abbiamo rilevato
                vehicle_a      TEXT NOT NULL,
                vehicle_b      TEXT NOT NULL,
                distance_m     DOUBLE PRECISION NOT NULL,
                threshold_m    INTEGER NOT NULL,              -- soglia usata in quel momento
                reason         TEXT,                          -- spiegazione di classify_pair
                seconds_apart  INTEGER                        -- differenza di tempo tra le due posizioni
            )
        """)
        for column, sql_type in [
            ("lat_a", "DOUBLE PRECISION"), ("lon_a", "DOUBLE PRECISION"),
            ("lat_b", "DOUBLE PRECISION"), ("lon_b", "DOUBLE PRECISION"),
            ("position_time_a", "TIMESTAMPTZ"), ("position_time_b", "TIMESTAMPTZ"),
        ]:
            cur.execute(f"ALTER TABLE alerts ADD COLUMN IF NOT EXISTS {column} {sql_type}")
    conn.commit()


# -----------------------------------------------------------------------------
# FUNZIONE: save_positions
# Salva i treni validi di questo giro. Restituisce quante righe NUOVE ha salvato.
# I %(nome)s sono "segnaposto" riempiti da psycopg: mai scrivere i valori
# direttamente nel testo SQL (SQL injection).
# -----------------------------------------------------------------------------
def save_positions(conn, positions):
    sql = """
        INSERT INTO train_positions
            (vehicle_id, units, trip_id, route, latitude, longitude,
             prev_station, next_station, position_time, received_at)
        VALUES
            (%(vehicle_id)s, %(units)s, %(trip_id)s, %(route)s, %(latitude)s, %(longitude)s,
             %(prev_station)s, %(next_station)s, %(position_time)s, %(received_at)s)
        ON CONFLICT (vehicle_id, position_time) DO NOTHING
    """
    saved = 0
    with conn.cursor() as cur:
        for record in positions:
            cur.execute(sql, record)
            saved += cur.rowcount  # 1 se ha inserito, 0 se era già presente
    conn.commit()
    return saved


# -----------------------------------------------------------------------------
# FUNZIONE: save_alerts
# Salva gli avvisi di questo giro.
# -----------------------------------------------------------------------------
def save_alerts(conn, alert_list):
    sql = """
        INSERT INTO alerts
            (detected_at, vehicle_a, vehicle_b, lat_a, lon_a, lat_b, lon_b,
             position_time_a, position_time_b, distance_m, threshold_m, reason, seconds_apart)
        VALUES
            (%(detected_at)s, %(vehicle_a)s, %(vehicle_b)s, %(lat_a)s, %(lon_a)s, %(lat_b)s, %(lon_b)s,
             %(position_time_a)s, %(position_time_b)s, %(distance_m)s, %(threshold_m)s,
             %(reason)s, %(seconds_apart)s)
    """
    with conn.cursor() as cur:
        for alert in alert_list:
            cur.execute(sql, alert)
    conn.commit()


# =============================================================================
# 7. CICLO
# =============================================================================

# -----------------------------------------------------------------------------
# FUNZIONE: run_once
# UN giro completo. Restituisce un piccolo riepilogo (utile anche per i test).
# Gli errori NON vengono gestiti qui ma in run_cycle_safely, qui sotto.
# -----------------------------------------------------------------------------
def run_once(conn, settings):
    # 1) Scaricare i dati
    data, received_at = fetch_trains_data(settings)
    if not data["trenes"]:
        logger.warning("Renfe ha risposto con una lista di treni VUOTA")

    # 2) Tenere solo i treni validi
    positions, discarded = parse_trains(data, received_at, settings.max_position_age_s)
    for train in positions:
        logger.debug(
            "Treno %s | lat %s lon %s | rotta %s | viaggio %s | posizione delle %s",
            train["vehicle_id"], train["latitude"], train["longitude"],
            train["route"], train["trip_id"], train["position_time"],
        )

    # 3) Trovare i treni troppo vicini
    alert_list = find_alerts(positions, received_at, settings.alert_distance_m)
    for alert in alert_list:
        logger.warning(
            "⚠️ AVVISO: treno %s (%.5f, %.5f) e treno %s (%.5f, %.5f) a %.0f m → %s (posizioni a %d s di distanza)",
            alert["vehicle_a"], alert["lat_a"], alert["lon_a"],
            alert["vehicle_b"], alert["lat_b"], alert["lon_b"],
            alert["distance_m"], alert["reason"], alert["seconds_apart"],
        )

    # 4) Salvare nel database
    saved_positions = save_positions(conn, positions)
    save_alerts(conn, alert_list)

    # 5) Riepilogo del giro in UNA riga
    discarded_text = ", ".join(f"{reason}: {count}" for reason, count in discarded.items()) or "nessuno"
    logger.info(
        "Treni letti: %d | validi: %d | scartati: %s | avvisi: %d (soglia %d m) | DB: %d posizioni nuove",
        len(data["trenes"]), len(positions), discarded_text,
        len(alert_list), settings.alert_distance_m, saved_positions,
    )
    return {"positions": len(positions), "alerts": len(alert_list), "saved": saved_positions}


# -----------------------------------------------------------------------------
# FUNZIONE: run_cycle_safely
# Esegue run_once e gestisce TUTTI gli errori, così il collector non si
# ferma mai. Restituisce la connessione da usare al giro dopo (che può essere
# una connessione NUOVA, se quella vecchia si era rotta).
# -----------------------------------------------------------------------------
def run_cycle_safely(conn, settings, reconnect=connect_with_retry):
    try:
        run_once(conn, settings)
    except FetchError as error:
        # Problema con Renfe: saltiamo questo giro, riproveremo al prossimo.
        logger.error("Giro saltato: %s", error)
    except psycopg.OperationalError as error:
        # La connessione al DB si è rotta (Postgres riavviato, rete...): ricolleghiamoci.
        logger.error("Connessione al database persa (%s): mi ricollego", error)
        try:
            conn.close()
        except psycopg.Error:
            pass
        conn = reconnect(settings)
    except psycopg.Error as error:
        # Altro errore del DB (es. un dato rifiutato): annulliamo il giro e andiamo avanti.
        logger.error("Errore del database, giro annullato: %s", error)
        conn.rollback()
    except Exception:
        # Errore imprevisto (un bug): lo scriviamo con tutti i dettagli ma NON ci fermiamo.
        logger.exception("Errore imprevisto nel giro")
    return conn


# -----------------------------------------------------------------------------
# FUNZIONE: setup_logging
# Messaggi con ora e livello, scritti su stdout in UTF-8 (così "→" e "⚠️"
# funzionano anche quando l'output finisce in un file o in Docker).
# -----------------------------------------------------------------------------
def setup_logging(level):
    logging.basicConfig(
        level=level,
        stream=sys.stdout,
        format="%(asctime)s %(levelname)-7s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


# -----------------------------------------------------------------------------
# FUNZIONE: main
# Il programma principale: configurazione → database → ciclo infinito.
# -----------------------------------------------------------------------------
def main():
    # Output in UTF-8 (anche per il messaggio di errore qui sotto) e senza
    # buffer: in Docker o in un file i messaggi compaiono subito, non a blocchi.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

    try:
        settings = load_settings()
    except ConfigError as error:
        print(f"ERRORE di configurazione: {error}")
        sys.exit(1)

    setup_logging(settings.log_level)
    logger.info("Posizioni INDICATIVE: questo programma NON è un sistema di sicurezza ferroviaria.")
    source = f"file {settings.source_file}" if settings.source_file else URL
    logger.info(
        "Fonte: %s | soglia %d m | un giro ogni %d s | posizioni valide fino a %d s",
        source, settings.alert_distance_m, settings.poll_interval_s, settings.max_position_age_s,
    )

    # "docker stop" non preme Ctrl+C: manda il segnale SIGTERM. Lo trasformiamo
    # in un Ctrl+C (KeyboardInterrupt), così anche in Docker il programma si
    # chiude in modo pulito (messaggio + connessione al DB chiusa).
    signal.signal(signal.SIGTERM, stop_on_sigterm)

    conn = None
    try:
        conn = connect_with_retry(settings)
        create_tables(conn)
        while True:  # ripeti PER SEMPRE (finché non premi Ctrl+C)
            started = time.monotonic()
            conn = run_cycle_safely(conn, settings)
            # Aspettiamo il tempo che MANCA ai 15 s (il giro stesso dura qualche secondo).
            elapsed = time.monotonic() - started
            time.sleep(max(0, settings.poll_interval_s - elapsed))
    except KeyboardInterrupt:
        logger.info("Collettore fermato.")
    finally:
        if conn is not None:
            conn.close()
            logger.info("Connessione al database chiusa.")


def stop_on_sigterm(signum, frame):
    raise KeyboardInterrupt


# "if __name__ == '__main__'" = esegui main() solo quando il file viene AVVIATO
# (py .\collector\renfe_collector.py), NON quando viene importato dai test.
if __name__ == "__main__":
    main()
