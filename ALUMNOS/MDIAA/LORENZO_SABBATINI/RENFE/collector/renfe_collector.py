# =============================================================================
# renfe_collector.py  ←  IL FILE DA AVVIARE:  py .\collector\renfe_collector.py
#
# Ogni 15 secondi scarica la posizione dei treni Renfe, scarta i dati non
# validi, stampa gli avvisi per i treni troppo vicini e salva tutto in Postgres.
#
# Tutto il codice è in questo file, diviso in sezioni, una per compito:
#   1. CONFIGURAZIONE  → impostazioni (URL, soglia, intervallo, database)
#   2. GEO             → calcolare la distanza tra due punti
#   3. API RENFE       → scaricare i dati da Renfe
#   4. PARSER          → estrarre i campi e validare i treni
#   5. AVVISI          → trovare i treni vicini e spiegare perché
#   6. DATABASE        → collegarsi a Postgres e salvare
#   7. CICLO           → un giro completo e il programma principale
# =============================================================================
import math                                 # funzioni matematiche (seno, coseno, radice...)
import os                                   # per leggere le variabili d'ambiente (es. la password del DB)
import sys                                  # per chiudere il programma se il DB non è raggiungibile
import time                                 # per mettere in pausa il programma (sleep)
from datetime import datetime, timezone     # per sapere l'ora attuale e convertire gli orari

import psycopg   # la libreria per parlare con PostgreSQL
import requests  # per scaricare dati da internet


# =============================================================================
# 1. CONFIGURAZIONE
# Tutte le IMPOSTAZIONI del progetto in un unico posto.
# Se vuoi cambiare un comportamento (soglia, intervallo, database...),
# cambia il valore qui e vale per tutto il programma.
# I nomi sono in MAIUSCOLO perché, per convenzione, sono COSTANTI.
# =============================================================================

# --- API di Renfe -------------------------------------------------------------
URL = "https://tiempo-real.largorecorrido.renfe.com/renfe-visor/flotaLD.json"

# --- Avvisi -------------------------------------------------------------------
THRESHOLD_METERS = 500          # sotto questa distanza tra due treni scatta l'avviso

# --- Ciclo --------------------------------------------------------------------
POLL_INTERVAL_SECONDS = 15      # ogni quanti secondi scarichiamo i dati (non scendere sotto 15)

# --- Database PostgreSQL ------------------------------------------------------
# os.environ.get("NOME", "valore") = leggi la variabile d'ambiente NOME;
# se non esiste, usa "valore". Così la PASSWORD non è scritta nel codice
# (il codice finisce su GitHub: una password scritta qui la vedrebbero tutti).
DB_HOST = os.environ.get("DB_HOST", "localhost")    # dove gira Postgres (localhost = questo PC)
DB_PORT = os.environ.get("DB_PORT", "5433")         # porta del Postgres in Docker (vedi docker-compose.yml)
DB_NAME = os.environ.get("DB_NAME", "renfe")        # nome del database
DB_USER = os.environ.get("DB_USER", "postgres")     # utente creato dall'installer
DB_PASSWORD = os.environ.get("DB_PASSWORD")         # nessun valore di default: va impostata

# --- Geografia ----------------------------------------------------------------
EARTH_RADIUS_METERS = 6371000   # raggio della Terra in metri


# =============================================================================
# 2. GEO
# Calcoli geografici: la distanza in metri tra due punti sulla Terra.
# =============================================================================

# -----------------------------------------------------------------------------
# FUNZIONE: distance_meters
# Riceve le coordinate di due punti (lat1, lon1) e (lat2, lon2)
# e restituisce la distanza tra loro in METRI.
# Non serve capire la matematica: basta sapere cosa entra e cosa esce.
# -----------------------------------------------------------------------------
def distance_meters(lat1, lon1, lat2, lon2):
    # Passo 1: le coordinate arrivano in GRADI, ma seno e coseno di Python
    # vogliono i RADIANTI (un'altra unità per misurare gli angoli). Le convertiamo.
    lat1_rad = math.radians(lat1)
    lat2_rad = math.radians(lat2)
    delta_lat = math.radians(lat2 - lat1)   # differenza di latitudine tra i due punti
    delta_lon = math.radians(lon2 - lon1)   # differenza di longitudine tra i due punti

    # Passo 2: formula di Haversine. Calcola l'ANGOLO tra i due punti
    # visto dal centro della Terra (la Terra è una sfera, non un foglio piatto).
    a = math.sin(delta_lat / 2) ** 2 + math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(delta_lon / 2) ** 2
    c = 2 * math.asin(math.sqrt(a))

    # Passo 3: angolo x raggio della Terra = distanza in metri lungo la superficie.
    return EARTH_RADIUS_METERS * c


# =============================================================================
# 3. API RENFE
# Scarica i dati dall'API di Renfe.
# =============================================================================

# -----------------------------------------------------------------------------
# FUNZIONE: fetch_trains_data
# Scarica i dati da Renfe e restituisce DUE valori:
#   - data:        il dizionario con i dati ("fechaActualizacion" e "trenes")
#   - received_at: il momento esatto in cui li abbiamo ricevuti (ora UTC)
# -----------------------------------------------------------------------------
def fetch_trains_data():
    # Chiediamo a Renfe la pagina all'indirizzo URL.
    # In "response" c'è la risposta del server (i dati + altre info, es. status_code).
    response = requests.get(URL)

    # Ora di ricezione. La teniamo come oggetto datetime (non come testo)
    # perché il database la salva direttamente come data.
    received_at = datetime.now(timezone.utc)

    # Trasformiamo il testo JSON in un DIZIONARIO Python.
    data = response.json()

    # "return a, b" restituisce due valori insieme.
    # Chi chiama la funzione li riceve così:  data, received_at = fetch_trains_data()
    return data, received_at


# =============================================================================
# 4. PARSER
# Trasforma i dati "grezzi" di Renfe in una lista di treni puliti e validi.
# =============================================================================

# -----------------------------------------------------------------------------
# FUNZIONE: parse_trains
# Riceve:
#   - data:        il dizionario scaricato da Renfe
#   - received_at: l'ora in cui l'abbiamo ricevuto
# Restituisce la lista dei treni BUONI. Ogni treno è un dizionario ("record")
# con i nostri nomi in inglese.
# I treni con dati sbagliati o ripetuti vengono scartati (con un messaggio).
# -----------------------------------------------------------------------------
def parse_trains(data, received_at):
    # "positions" è la lista dove mettiamo i treni BUONI (validi e non ripetuti).
    positions = []
    # "seen_ids" è un insieme (set) dove ricordiamo gli id dei treni già messi in
    # lista. Serve a riconoscere se un treno compare due volte.
    seen_ids = set()

    # Ciclo FOR: ripete il blocco qui sotto una volta per OGNI treno della lista
    # "trenes". A ogni giro, la variabile "train" contiene un treno diverso.
    # .get("trenes", []) = se la lista manca, usa una lista vuota (niente errore).
    for train in data.get("trenes", []):

        # In questa API ogni treno è UNA sola scatola, con tutti i campi dentro:
        #   {"codComercial": "18014", "mat": "449009", "latitud": 42.27,
        #    "longitud": -3.88, "time": 1794502072, "codOrigen": "11511",
        #    "codDestino": "10000", "codEstAnt": "11014", "codEstSig": "14100", ...}
        # .get(chiave) restituisce None se il campo manca.

        # DATA/ORA DELLA POSIZIONE: "time" è un numero di secondi dal 1/1/1970.
        # Se c'è lo convertiamo in una data, altrimenti None.
        train_time = train.get("time")
        if train_time is not None:
            position_time = datetime.fromtimestamp(int(train_time), tz=timezone.utc)
        else:
            position_time = None

        # ROTTA: l'API non ha un campo "linea", ma ha stazione di origine e di
        # destinazione. Le uniamo in un testo tipo "11511-10000".
        origin = train.get("codOrigen")
        destination = train.get("codDestino")
        if origin is not None and destination is not None:
            route = f"{origin}-{destination}"
        else:
            route = None

        # Costruiamo un dizionario "pulito" con i campi che ci servono.
        # I nomi a sinistra sono i NOSTRI (in inglese), quelli dentro .get() sono di Renfe.
        record = {
            "vehicle_id": train.get("mat"),             # matricola del treno (es. "449009")
            "latitude": train.get("latitud"),           # latitudine
            "longitude": train.get("longitud"),         # longitudine
            "route": route,                             # origine-destinazione
            "trip_id": train.get("codComercial"),       # numero commerciale del servizio (es. "18014")
            "position_time": position_time,             # ora della posizione (di QUESTO treno)
            "received_at": received_at,                 # ora in cui l'abbiamo ricevuto
            "prev_station": train.get("codEstAnt"),     # stazione precedente
            "next_station": train.get("codEstSig"),     # stazione successiva
            "timestamp": train_time,                    # ora della posizione in secondi (per fare sottrazioni)
        }

        # VALIDAZIONE 1: coordinate mancanti.
        # "continue" = salta il resto del blocco e passa al treno successivo
        # (quindi questo treno NON viene aggiunto a "positions").
        if record["latitude"] is None or record["longitude"] is None:
            print(f"Treno {record['vehicle_id']} scartato: coordinate mancanti")
            continue

        # VALIDAZIONE 2: coordinate impossibili.
        # La latitudine esiste solo tra -90 e 90, la longitudine tra -180 e 180.
        if not -90 <= record["latitude"] <= 90 or not -180 <= record["longitude"] <= 180:
            print(f"Treno {record['vehicle_id']} scartato: coordinate fuori range")
            continue

        # VALIDAZIONE 3: duplicati.
        # Il feed a volte ripete la stessa matricola (stesso treno fisico su due servizi).
        if record["vehicle_id"] in seen_ids:
            print(f"Treno {record['vehicle_id']} scartato: duplicato")
            continue
        seen_ids.add(record["vehicle_id"])

        # Il treno ha superato tutti i controlli: lo aggiungiamo alla lista.
        positions.append(record)

    return positions


# =============================================================================
# 5. AVVISI
# Trova le coppie di treni troppo vicini e spiega PERCHÉ sono vicini.
# =============================================================================

# -----------------------------------------------------------------------------
# FUNZIONE: classify_pair
# Riceve due treni VICINI e prova a spiegare perché sono vicini, usando la
# stazione precedente ("prev_station") e successiva ("next_station") di ognuno.
# Restituisce una frase.
#
# ATTENZIONE: sono DEDUZIONI. Il feed non dice su che binario è un treno:
# guardiamo solo da dove viene e dove va.
# -----------------------------------------------------------------------------
def classify_pair(train_a, train_b):
    # Copiamo le 4 stazioni in variabili corte.
    a_prev = train_a["prev_station"]
    a_next = train_a["next_station"]
    b_prev = train_b["prev_station"]
    b_next = train_b["next_station"]

    # Se manca anche solo una stazione non possiamo dedurre niente.
    if None in (a_prev, a_next, b_prev, b_next):
        return "dati delle stazioni mancanti, impossibile classificare"

    # Un treno è FERMO in stazione quando stazione precedente = stazione successiva.
    # (In quel caso Renfe gli dà le coordinate della stazione, non quelle GPS.)
    a_stopped = a_prev == a_next
    b_stopped = b_prev == b_next

    # CASO 1: fermi entrambi nella STESSA stazione → per forza binari diversi.
    if a_stopped and b_stopped and a_prev == b_prev:
        return f"fermi entrambi in stazione {a_prev} (binari diversi, dedotto)"

    # CASO 2: STESSA DIREZIONE sullo stesso tratto. Probabilmente sullo stesso
    # binario, uno dietro l'altro: è il caso da controllare davvero.
    if a_prev == b_prev and a_next == b_next:
        return f"STESSA DIREZIONE sul tratto {a_prev}→{a_next} ← DA CONTROLLARE"

    # CASO 3: DIREZIONI OPPOSTE (uno va da X a Y, l'altro da Y a X) → si incrociano.
    if a_prev == b_next and a_next == b_prev:
        return f"incrocio in direzioni opposte tra {a_prev} e {a_next} (binari diversi, dedotto)"

    # CASO 4: uno è fermo in una stazione e l'altro sta arrivando o partendo da lì.
    if a_stopped and a_prev in (b_prev, b_next):
        return f"treno {train_a['vehicle_id']} fermo in stazione {a_prev}, l'altro in arrivo/partenza"
    if b_stopped and b_prev in (a_prev, a_next):
        return f"treno {train_b['vehicle_id']} fermo in stazione {b_prev}, l'altro in arrivo/partenza"

    # CASO 5: hanno almeno una stazione in comune.
    # "&" tra due insiemi = gli elementi che stanno in ENTRAMBI.
    common = {a_prev, a_next} & {b_prev, b_next}
    if common:
        station = common.pop()
        return f"vicino alla stazione {station} (uno in arrivo, l'altro in partenza)"

    # CASO 6: nessuna stazione in comune → tratti diversi che passano vicini.
    return "tratti diversi che passano vicini"


# -----------------------------------------------------------------------------
# FUNZIONE: find_alerts
# Confronta OGNI treno con OGNI altro treno e restituisce la lista degli
# avvisi (coppie più vicine della soglia). Ogni avviso è un dizionario.
# -----------------------------------------------------------------------------
def find_alerts(positions, detected_at):
    alert_list = []

    # Due cicli uno dentro l'altro. i e j sono le POSIZIONI nella lista.
    for i in range(len(positions)):
        # j parte da i + 1: niente treno con se stesso, niente coppia ripetuta (A-B e poi B-A).
        for j in range(i + 1, len(positions)):
            train_a = positions[i]
            train_b = positions[j]

            distance = distance_meters(
                train_a["latitude"], train_a["longitude"],
                train_b["latitude"], train_b["longitude"],
            )

            # Se non sono abbastanza vicini, passiamo alla coppia successiva.
            if distance >= THRESHOLD_METERS:
                continue

            # Le due posizioni non sono sempre dello stesso istante: quanti secondi
            # le separano? abs() = valore assoluto (sempre positivo).
            seconds_apart = None
            if train_a["timestamp"] is not None and train_b["timestamp"] is not None:
                seconds_apart = abs(int(train_a["timestamp"]) - int(train_b["timestamp"]))

            # Prepariamo l'avviso con tutte le informazioni utili
            # (le stesse colonne della tabella "alerts" del database).
            alert_list.append({
                "detected_at": detected_at,
                "vehicle_a": train_a["vehicle_id"],
                "vehicle_b": train_b["vehicle_id"],
                "distance_m": distance,
                "threshold_m": THRESHOLD_METERS,
                "reason": classify_pair(train_a, train_b),
                "seconds_apart": seconds_apart,
            })

    return alert_list


# =============================================================================
# 6. DATABASE
# Tutto quello che riguarda PostgreSQL: collegarsi, creare le tabelle, salvare.
# =============================================================================

# -----------------------------------------------------------------------------
# FUNZIONE: connect_db
# Apre la connessione a PostgreSQL e la restituisce.
# Se non ci riesce, spiega perché e chiude il programma.
# -----------------------------------------------------------------------------
def connect_db():
    if DB_PASSWORD is None:
        print("ERRORE: manca la password del database.")
        print('Prima di avviare scrivi nel terminale:  $env:DB_PASSWORD = "la_tua_password"')
        sys.exit(1)  # chiude il programma

    try:
        conn = psycopg.connect(
            host=DB_HOST,
            port=DB_PORT,
            dbname=DB_NAME,
            user=DB_USER,
            password=DB_PASSWORD,
            connect_timeout=5,  # se Postgres non risponde entro 5 s, rinuncia
        )
    except psycopg.OperationalError as error:
        # OperationalError = Postgres spento, password sbagliata, database inesistente...
        print(f"ERRORE: impossibile collegarsi al database '{DB_NAME}' su {DB_HOST}:{DB_PORT}")
        print(f"Dettaglio: {error}")
        sys.exit(1)

    print(f"Collegato al database '{DB_NAME}' su {DB_HOST}:{DB_PORT}")
    return conn


# -----------------------------------------------------------------------------
# FUNZIONE: create_tables
# Crea le due tabelle, SOLO se non esistono già ("IF NOT EXISTS").
# Così puoi avviare il programma quante volte vuoi senza perdere i dati.
#   train_positions: una riga per ogni posizione letta
#   alerts:          una riga per ogni avviso (due treni troppo vicini)
# -----------------------------------------------------------------------------
def create_tables(conn):
    # Il "cursore" è lo strumento con cui mandiamo comandi SQL.
    # Il "with" lo chiude da solo alla fine del blocco.
    with conn.cursor() as cur:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS train_positions (
                id             BIGSERIAL PRIMARY KEY,         -- numero progressivo automatico
                vehicle_id     TEXT NOT NULL,                 -- matricola del treno
                trip_id        TEXT,                          -- numero commerciale del servizio
                route          TEXT,                          -- origine-destinazione
                latitude       DOUBLE PRECISION NOT NULL,
                longitude      DOUBLE PRECISION NOT NULL,
                prev_station   TEXT,                          -- stazione precedente
                next_station   TEXT,                          -- stazione successiva
                position_time  TIMESTAMPTZ,                   -- ora della posizione (da Renfe)
                received_at    TIMESTAMPTZ NOT NULL,          -- ora in cui l'abbiamo ricevuta
                -- Se Renfe non ha aggiornato un treno, ci rimanda la STESSA posizione
                -- con lo STESSO orario: questa regola impedisce di salvarla due volte.
                UNIQUE (vehicle_id, position_time)
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS alerts (
                id             BIGSERIAL PRIMARY KEY,
                detected_at    TIMESTAMPTZ NOT NULL,          -- quando l'abbiamo rilevato
                vehicle_a      TEXT NOT NULL,
                vehicle_b      TEXT NOT NULL,
                distance_m     DOUBLE PRECISION NOT NULL,     -- distanza in metri
                threshold_m    INTEGER NOT NULL,              -- soglia usata in quel momento
                reason         TEXT,                          -- spiegazione di classify_pair
                seconds_apart  INTEGER                        -- differenza di tempo tra le due posizioni
            )
        """)
    # commit = "conferma": senza commit Postgres non salva davvero le modifiche.
    conn.commit()


# -----------------------------------------------------------------------------
# FUNZIONE: save_positions
# Salva i treni validi di questo giro. Restituisce quante righe NUOVE ha salvato.
# -----------------------------------------------------------------------------
def save_positions(conn, positions):
    # I %(nome)s sono "segnaposto": psycopg li riempie con i valori del record
    # che hanno la stessa chiave. Non si scrivono MAI i valori direttamente
    # dentro il testo SQL (sarebbe insicuro: SQL injection).
    # ON CONFLICT DO NOTHING = se la posizione c'è già, non fare niente (niente errore).
    sql = """
        INSERT INTO train_positions
            (vehicle_id, trip_id, route, latitude, longitude,
             prev_station, next_station, position_time, received_at)
        VALUES
            (%(vehicle_id)s, %(trip_id)s, %(route)s, %(latitude)s, %(longitude)s,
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
            (detected_at, vehicle_a, vehicle_b, distance_m, threshold_m, reason, seconds_apart)
        VALUES
            (%(detected_at)s, %(vehicle_a)s, %(vehicle_b)s, %(distance_m)s,
             %(threshold_m)s, %(reason)s, %(seconds_apart)s)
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
# UN giro completo. Ogni riga chiama una delle funzioni definite sopra.
# -----------------------------------------------------------------------------
def run_once(conn):
    # 1) Scaricare i dati da Renfe
    data, received_at = fetch_trains_data()

    # 2) Estrarre i campi e tenere solo i treni validi
    positions = parse_trains(data, received_at)

    # 3) Stampare la posizione di ogni treno
    for train in positions:
        print(
            f"Treno {train['vehicle_id']} | "
            f"lat {train['latitude']} lon {train['longitude']} | "
            f"rotta {train['route']} | viaggio {train['trip_id']} | "
            f"posizione delle {train['position_time']} | ricevuto alle {train['received_at']}"
        )

    # 4) Trovare i treni troppo vicini e stamparli
    alert_list = find_alerts(positions, received_at)
    for alert in alert_list:
        # Se le due posizioni non sono dello stesso istante, lo segnaliamo.
        time_note = ""
        if alert["seconds_apart"]:
            time_note = f" (posizioni a {alert['seconds_apart']} s di distanza)"
        # "{...:.0f}" stampa il numero senza decimali.
        print(
            f"⚠️ ALERT: treno {alert['vehicle_a']} e treno {alert['vehicle_b']} "
            f"a {alert['distance_m']:.0f} m → {alert['reason']}{time_note}"
        )

    # 5) Salvare nel database
    saved_positions = save_positions(conn, positions)
    save_alerts(conn, alert_list)

    # 6) Riepilogo del giro
    # Contiamo gli avvisi "stessa direzione" (i più importanti).
    same_direction = 0
    for alert in alert_list:
        if alert["reason"].startswith("STESSA DIREZIONE"):
            same_direction += 1

    print(
        f"Treni validi: {len(positions)} | Avvisi: {len(alert_list)} "
        f"(di cui stessa direzione: {same_direction}) | Soglia: {THRESHOLD_METERS} m"
    )
    print(
        f"Database: {saved_positions} posizioni nuove salvate "
        f"({len(positions) - saved_positions} già presenti), {len(alert_list)} avvisi salvati"
    )


# =============================================================================
# PROGRAMMA PRINCIPALE
# =============================================================================

# Prima di tutto: colleghiamoci al database e creiamo le tabelle (se mancano).
conn = connect_db()
create_tables(conn)

print(f"Collettore avviato: un giro ogni {POLL_INTERVAL_SECONDS} s. Premi Ctrl+C per fermarlo.")

# try / except / finally:
#   try     → il lavoro normale
#   except  → cosa fare se premi Ctrl+C (KeyboardInterrupt): messaggio pulito
#   finally → eseguito SEMPRE alla fine: chiudiamo la connessione al database
try:
    while True:  # ripeti PER SEMPRE (finché non premi Ctrl+C)
        print(f"\n===== Giro delle {datetime.now().strftime('%H:%M:%S')} =====")
        run_once(conn)
        time.sleep(POLL_INTERVAL_SECONDS)  # aspetta 15 secondi
except KeyboardInterrupt:
    print("\nCollettore fermato.")
finally:
    conn.close()
    print("Connessione al database chiusa.")
