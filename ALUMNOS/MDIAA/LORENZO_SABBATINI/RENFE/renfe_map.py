# =============================================================================
# renfe_map.py  ←  LA MAPPA:  py .\renfe_map.py   poi apri  http://localhost:8000
#
# Un piccolo server web che legge i dati salvati da renfe_collector.py nel
# database Postgres e li disegna su una mappa fatta con FOLIUM.
#
# Folium è una libreria Python che crea mappe interattive: noi scriviamo solo
# Python (marker, linee, popup) e folium produce la pagina HTML con la mappa.
# Installala una volta sola con:   py -m pip install folium
#
# I due programmi lavorano insieme, in DUE terminali diversi:
#   terminale 1:  py .\collector\renfe_collector.py   → scarica i treni e li salva nel DB
#   terminale 2:  py .\renfe_map.py                   → legge il DB e mostra la mappa
#
# NOTA: mappa provvisoria. Verrà sostituita dal frontend della Fase 6
# (frontend/ + API FastAPI) e poi eliminata (vedi PLAN.md).
#
# Ogni volta che il browser apre la pagina, la mappa viene ricostruita con i
# dati più recenti. La pagina si ricarica da sola ogni REFRESH_SECONDS secondi.
#
# Sezioni:
#   1. CONFIGURAZIONE  → porta del server, finestre di tempo, colori, database
#   2. QUERY           → le domande SQL che facciamo al database
#   3. MAPPA (FOLIUM)  → costruire la mappa con treni, avvisi e scie
#   4. SERVER WEB      → risponde al browser con la mappa
#   5. PROGRAMMA PRINCIPALE
# =============================================================================
import html                                         # per scrivere testo sicuro dentro l'HTML
import os                                           # per leggere le variabili d'ambiente
import sys                                          # per chiudere il programma in caso di errore
from datetime import datetime, timezone             # per lavorare con date e ore
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse                   # per leggere l'indirizzo chiesto dal browser

import folium                       # la libreria per le mappe
import psycopg
from psycopg.rows import dict_row   # così ogni riga del DB arriva come dizionario


# =============================================================================
# 1. CONFIGURAZIONE
# =============================================================================

# --- Server web ---------------------------------------------------------------
SERVER_HOST = "127.0.0.1"   # solo questo PC può aprire la mappa
SERVER_PORT = 8000          # indirizzo: http://localhost:8000
REFRESH_SECONDS = 15        # ogni quanto la pagina si ricarica (come il collettore)

# --- Finestre di tempo --------------------------------------------------------
# "Treni attuali" = l'ultima posizione di ogni treno ricevuta negli ultimi
# SNAPSHOT_MINUTES minuti, contati dall'ULTIMO dato presente nel DB (non da adesso):
# così la mappa mostra qualcosa anche se il collettore è fermo da un po'.
SNAPSHOT_MINUTES = 5
TRAIL_MINUTES = 60          # quanto è lunga la "scia" di ogni treno
STALE_AFTER_SECONDS = 60    # dopo quanti secondi senza dati nuovi diciamo "dati vecchi"

# --- Mappa --------------------------------------------------------------------
SPAIN_CENTER = [40.2, -3.7]     # dove guarda la mappa se non ci sono treni
SPAIN_ZOOM = 6

# --- Colori -------------------------------------------------------------------
COLOR_MOVING = "#6b2c91"    # treno in movimento (viola Renfe)
COLOR_STOPPED = "#8a8a90"   # treno fermo in stazione
COLOR_DANGER = "#dc2626"    # avviso "stessa direzione" (il più importante)
COLOR_WARN = "#d97706"      # altro avviso

# --- Database (stesse variabili di renfe_collector.py) ------------------------
DB_HOST = os.environ.get("DB_HOST", "localhost")
DB_PORT = os.environ.get("DB_PORT", "5433")
DB_NAME = os.environ.get("DB_NAME", "renfe")
DB_USER = os.environ.get("DB_USER", "postgres")
DB_PASSWORD = os.environ.get("DB_PASSWORD")


# =============================================================================
# 2. QUERY
# Ogni funzione apre una connessione, fa UNA domanda al database e restituisce
# il risultato come lista di dizionari.
# =============================================================================

def connect_db():
    return psycopg.connect(
        host=DB_HOST,
        port=DB_PORT,
        dbname=DB_NAME,
        user=DB_USER,
        password=DB_PASSWORD,
        connect_timeout=5,
        row_factory=dict_row,
    )


def run_query(sql, params=None):
    # "with" chiude da solo la connessione alla fine.
    with connect_db() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall()


# -----------------------------------------------------------------------------
# FUNZIONE: get_trains
# L'ultima posizione di ogni treno (una riga per treno).
# DISTINCT ON (vehicle_id) + ORDER BY ... DESC = "per ogni treno tieni solo
# la riga più recente". È un comando speciale di PostgreSQL.
# -----------------------------------------------------------------------------
def get_trains():
    return run_query("""
        SELECT DISTINCT ON (vehicle_id)
               vehicle_id, trip_id, route, latitude, longitude,
               prev_station, next_station, position_time, received_at
        FROM train_positions
        WHERE received_at >= (SELECT max(received_at) FROM train_positions)
                             - make_interval(mins => %(minutes)s)
        ORDER BY vehicle_id, position_time DESC NULLS LAST
    """, {"minutes": SNAPSHOT_MINUTES})


# -----------------------------------------------------------------------------
# FUNZIONE: get_current_alerts
# Gli avvisi dell'ULTIMO giro del collettore (quelli "di adesso").
# -----------------------------------------------------------------------------
def get_current_alerts():
    return run_query("""
        SELECT vehicle_a, vehicle_b, distance_m, reason, seconds_apart
        FROM alerts
        WHERE detected_at = (SELECT max(received_at) FROM train_positions)
        ORDER BY distance_m
    """)


# -----------------------------------------------------------------------------
# FUNZIONE: get_trails
# Le posizioni di TUTTI i treni negli ultimi TRAIL_MINUTES minuti, in ordine
# di treno e di tempo. Unite da una linea formano la "scia" di ogni treno.
# -----------------------------------------------------------------------------
def get_trails():
    return run_query("""
        SELECT vehicle_id, latitude, longitude
        FROM train_positions
        WHERE received_at >= (SELECT max(received_at) FROM train_positions)
                             - make_interval(mins => %(minutes)s)
        ORDER BY vehicle_id, position_time
    """, {"minutes": TRAIL_MINUTES})


# -----------------------------------------------------------------------------
# FUNZIONE: get_last_received
# Quando è arrivato l'ultimo dato? Serve per dire se il collettore sta
# girando oppure se i dati sono vecchi. None se il DB è vuoto.
# -----------------------------------------------------------------------------
def get_last_received():
    return run_query("SELECT max(received_at) AS last_received FROM train_positions")[0]["last_received"]


# =============================================================================
# 3. MAPPA (FOLIUM)
# =============================================================================

# Piccole funzioni di aiuto ----------------------------------------------------

def is_stopped(train):
    # Fermo in stazione = stazione precedente uguale alla successiva.
    return train["prev_station"] is not None and train["prev_station"] == train["next_station"]


def is_same_direction(alert):
    return (alert["reason"] or "").startswith("STESSA DIREZIONE")


def esc(value):
    # Il testo che arriva dal DB va "messo in sicurezza" prima di finire
    # nell'HTML (altrimenti un < o un & potrebbero rompere la pagina).
    return html.escape(str(value if value is not None else "–"))


def local_time(moment):
    # Le date nel DB sono in UTC: le mostriamo nell'ora del PC.
    return moment.astimezone().strftime("%H:%M:%S") if moment else "–"


# -----------------------------------------------------------------------------
# FUNZIONE: alert_level_by_train
# Per ogni treno coinvolto in un avviso: "danger" (stessa direzione) oppure
# "warn" (altro avviso). Serve a colorare il bordo del pallino.
# -----------------------------------------------------------------------------
def alert_level_by_train(alerts):
    levels = {}
    for alert in alerts:
        level = "danger" if is_same_direction(alert) else "warn"
        for vehicle_id in (alert["vehicle_a"], alert["vehicle_b"]):
            if levels.get(vehicle_id) != "danger":   # "danger" vince sempre
                levels[vehicle_id] = level
    return levels


# -----------------------------------------------------------------------------
# FUNZIONE: popup_html
# Il riquadro che si apre cliccando su un treno.
# -----------------------------------------------------------------------------
def popup_html(train):
    origin, _, destination = (train["route"] or "–-–").partition("-")
    if is_stopped(train):
        state = f"fermo in stazione {esc(train['prev_station'])}"
    else:
        state = f"in viaggio {esc(train['prev_station'])} → {esc(train['next_station'])}"
    return f"""
        <b style="font-size:14px">Treno {esc(train['vehicle_id'])}</b>
        <table style="margin-top:6px; font-size:12px">
          <tr><td style="color:#6b6b70; padding-right:10px">Servizio</td><td>{esc(train['trip_id'])}</td></tr>
          <tr><td style="color:#6b6b70; padding-right:10px">Rotta</td><td>{esc(origin)} → {esc(destination)}</td></tr>
          <tr><td style="color:#6b6b70; padding-right:10px">Stato</td><td>{state}</td></tr>
          <tr><td style="color:#6b6b70; padding-right:10px">Posizione delle</td><td>{local_time(train['position_time'])}</td></tr>
          <tr><td style="color:#6b6b70; padding-right:10px">Coordinate</td><td>{train['latitude']:.5f}, {train['longitude']:.5f}</td></tr>
        </table>
    """


# -----------------------------------------------------------------------------
# FUNZIONE: info_box_html
# Il riquadro fisso in basso a sinistra: stato dei dati, numeri e legenda.
# -----------------------------------------------------------------------------
def info_box_html(trains, alerts, last_received):
    if last_received is None:
        status_color, status_text = COLOR_DANGER, "Nessun dato nel DB: avvia renfe_collector.py"
    else:
        age_seconds = (datetime.now(timezone.utc) - last_received).total_seconds()
        if age_seconds > STALE_AFTER_SECONDS:
            minutes = round(age_seconds / 60)
            status_color, status_text = COLOR_WARN, f"Dati vecchi: ultimo giro {minutes} min fa (collettore fermo?)"
        else:
            status_color, status_text = "#16a34a", f"In diretta · ultimo giro alle {local_time(last_received)}"

    same_direction = sum(1 for alert in alerts if is_same_direction(alert))

    def dot(color):
        return f'<span style="display:inline-block;width:10px;height:10px;border-radius:50%;background:{color}"></span>'

    def line(color):
        return f'<span style="display:inline-block;width:14px;height:3px;border-radius:2px;background:{color};vertical-align:middle"></span>'

    return f"""
    <div style="position:fixed; bottom:24px; left:12px; z-index:1000; max-width:300px;
                background:#fff; color:#1d1d1f; border:1px solid #e3e3e0; border-radius:10px;
                padding:12px 14px; font:13px/1.45 system-ui,'Segoe UI',sans-serif;
                box-shadow:0 4px 14px rgba(0,0,0,.12)">
      <b style="font-size:15px">Treni Renfe · Larga Distancia</b>
      <div style="margin-top:4px; font-size:12px; color:#6b6b70">{dot(status_color)} {esc(status_text)}</div>
      <div style="margin-top:8px">
        <b>{len(trains)}</b> treni ·
        <b>{len(alerts)}</b> avvisi ·
        <b style="color:{COLOR_DANGER}">{same_direction}</b> stessa direzione
      </div>
      <div style="margin-top:8px; font-size:12px; color:#6b6b70; display:grid; grid-template-columns:1fr 1fr; gap:2px 10px">
        <span>{dot(COLOR_MOVING)} in viaggio</span>
        <span>{dot(COLOR_STOPPED)} fermo in stazione</span>
        <span>{line(COLOR_DANGER)} stessa direzione</span>
        <span>{line(COLOR_WARN)} altro avviso</span>
      </div>
    </div>
    """


# -----------------------------------------------------------------------------
# FUNZIONE: keep_view_script
# La pagina si ricarica ogni 15 s: senza questo pezzo di JavaScript, a ogni
# ricarica la mappa tornerebbe all'inquadratura iniziale. Così invece si
# ricorda zoom e posizione (nella memoria della scheda del browser).
# -----------------------------------------------------------------------------
def keep_view_script(map_name):
    # "DOMContentLoaded" = aspetta che la pagina sia pronta: folium scrive questo
    # pezzo PRIMA del codice che crea la mappa, quindi senza attesa non la troverebbe.
    return f"""
    document.addEventListener("DOMContentLoaded", function () {{
      var map = {map_name};
      try {{
        var saved = JSON.parse(sessionStorage.getItem("renfe-view"));
        if (saved) map.setView([saved.lat, saved.lng], saved.zoom, {{ animate: false }});
      }} catch (e) {{}}
      map.on("moveend", function () {{
        var c = map.getCenter();
        try {{ sessionStorage.setItem("renfe-view", JSON.stringify({{ lat: c.lat, lng: c.lng, zoom: map.getZoom() }})); }} catch (e) {{}}
      }});
    }});
    """


# -----------------------------------------------------------------------------
# FUNZIONE: build_map
# Riceve i dati già letti dal DB e costruisce la mappa folium.
# Restituisce l'oggetto mappa (folium.Map).
# -----------------------------------------------------------------------------
def build_map(trains, alerts, trail_rows, last_received):
    levels = alert_level_by_train(alerts)

    # --- La mappa di base ---
    # Sfondo: OpenStreetMap (gratis, senza chiave). prefer_canvas = disegna
    # i pallini in modo più veloce (sono tanti).
    m = folium.Map(location=SPAIN_CENTER, zoom_start=SPAIN_ZOOM, tiles="OpenStreetMap", prefer_canvas=True)

    # --- Gli "strati": si possono accendere e spegnere dal menu in alto a destra ---
    trail_layer = folium.FeatureGroup(name=f"Scie (ultimi {TRAIL_MINUTES} min)", show=False)
    alert_layer = folium.FeatureGroup(name="Avvisi")
    moving_layer = folium.FeatureGroup(name="Treni in viaggio")
    stopped_layer = folium.FeatureGroup(name="Treni fermi in stazione")

    # --- Scie: raggruppiamo le posizioni per treno e le uniamo con una linea ---
    trails = {}
    for row in trail_rows:
        trails.setdefault(row["vehicle_id"], []).append([row["latitude"], row["longitude"]])
    for vehicle_id, points in trails.items():
        if len(points) > 1:
            folium.PolyLine(
                points, color=COLOR_MOVING, weight=2, opacity=0.5, dash_array="5 5",
                tooltip=f"Scia del treno {esc(vehicle_id)}",
            ).add_to(trail_layer)

    # --- Avvisi: una linea tra i due treni troppo vicini ---
    by_id = {train["vehicle_id"]: train for train in trains}
    for alert in alerts:
        train_a = by_id.get(alert["vehicle_a"])
        train_b = by_id.get(alert["vehicle_b"])
        if train_a is None or train_b is None:
            continue
        time_note = f" · posizioni a {alert['seconds_apart']} s" if alert["seconds_apart"] else ""
        folium.PolyLine(
            [[train_a["latitude"], train_a["longitude"]], [train_b["latitude"], train_b["longitude"]]],
            color=COLOR_DANGER if is_same_direction(alert) else COLOR_WARN,
            weight=5, opacity=0.9,
            tooltip=(f"{esc(alert['vehicle_a'])} ↔ {esc(alert['vehicle_b'])}: "
                     f"{alert['distance_m']:.0f} m · {esc(alert['reason'])}{time_note}"),
        ).add_to(alert_layer)

    # --- Treni: un pallino per treno ---
    for train in trains:
        stopped = is_stopped(train)
        level = levels.get(train["vehicle_id"])          # None, "warn" o "danger"
        if level == "danger":
            border = COLOR_DANGER
        elif level == "warn":
            border = COLOR_WARN
        else:
            border = "#ffffff"
        folium.CircleMarker(
            location=[train["latitude"], train["longitude"]],
            radius=8 if level else 6,
            color=border,
            weight=3 if level else 1.5,
            fill=True,
            fill_color=COLOR_STOPPED if stopped else COLOR_MOVING,
            fill_opacity=0.95,
            tooltip=f"{esc(train['vehicle_id'])} · servizio {esc(train['trip_id'])}",
            popup=folium.Popup(popup_html(train), max_width=320),
        ).add_to(stopped_layer if stopped else moving_layer)

    # Ordine di aggiunta = ordine di disegno: i treni sopra le linee.
    for layer in (trail_layer, alert_layer, moving_layer, stopped_layer):
        layer.add_to(m)
    folium.LayerControl(collapsed=False).add_to(m)

    # Inquadriamo tutti i treni (se ce ne sono).
    if trains:
        m.fit_bounds([[t["latitude"], t["longitude"]] for t in trains], padding=(30, 30))

    # --- Extra nella pagina: riquadro informativo, ricarica automatica, vista ricordata ---
    root = m.get_root()
    root.header.add_child(folium.Element(f'<meta http-equiv="refresh" content="{REFRESH_SECONDS}">'))
    root.header.add_child(folium.Element("<title>Mappa Treni Renfe</title>"))
    root.html.add_child(folium.Element(info_box_html(trains, alerts, last_received)))
    root.script.add_child(folium.Element(keep_view_script(m.get_name())))

    return m


# -----------------------------------------------------------------------------
# FUNZIONE: map_page
# Legge il DB, costruisce la mappa e la restituisce come pagina HTML (testo).
# -----------------------------------------------------------------------------
def map_page():
    m = build_map(get_trains(), get_current_alerts(), get_trails(), get_last_received())
    return m.get_root().render()


# =============================================================================
# 4. SERVER WEB
# Il browser chiede un indirizzo ("path") e noi rispondiamo:
#   /   → la mappa, ricostruita con gli ultimi dati del DB
# =============================================================================

class MapHandler(BaseHTTPRequestHandler):

    # Viene chiamata da sola ogni volta che il browser fa una richiesta GET.
    def do_GET(self):
        path = urlparse(self.path).path
        if path not in ("/", "/index.html"):
            self.send_page("<h1>Pagina non trovata</h1>", status=404)
            return

        try:
            self.send_page(map_page())
        except psycopg.OperationalError as error:
            # Il DB non risponde (spento, password sbagliata...): lo diciamo nella pagina.
            self.send_error_page(f"Database non raggiungibile: {error}")
        except psycopg.errors.UndefinedTable:
            self.send_error_page("Tabelle mancanti: avvia prima renfe_collector.py")

    def send_error_page(self, message):
        # Anche la pagina di errore si ricarica da sola: appena il DB torna, torna la mappa.
        self.send_page(
            f'<meta charset="utf-8"><meta http-equiv="refresh" content="{REFRESH_SECONDS}">'
            f'<p style="font-family:system-ui; color:{COLOR_DANGER}">⚠ {esc(message)}</p>',
            status=503,
        )

    def send_page(self, page, status=200):
        body = page.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")   # dati sempre freschi
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    # Di default il server stampa una riga per ogni richiesta: troppo rumore.
    # Stampiamo solo gli errori.
    def log_message(self, format, *args):
        if len(args) > 1 and str(args[1]).startswith(("4", "5")):
            super().log_message(format, *args)


# =============================================================================
# 5. PROGRAMMA PRINCIPALE
# "if __name__ == '__main__'" = esegui questo blocco solo quando il file viene
# AVVIATO (py .\renfe_map.py), non quando viene importato da un altro file.
# =============================================================================

if __name__ == "__main__":
    if DB_PASSWORD is None:
        print("ERRORE: manca la password del database.")
        print('Prima di avviare scrivi nel terminale:  $env:DB_PASSWORD = "la_tua_password"')
        sys.exit(1)

    # Controllo iniziale: meglio scoprire subito se il DB non risponde.
    try:
        get_last_received()
    except psycopg.OperationalError as error:
        print(f"ERRORE: impossibile collegarsi al database '{DB_NAME}' su {DB_HOST}:{DB_PORT}")
        print(f"Dettaglio: {error}")
        sys.exit(1)
    except psycopg.errors.UndefinedTable:
        print("ERRORE: le tabelle non esistono ancora. Avvia prima renfe_collector.py.")
        sys.exit(1)

    server = ThreadingHTTPServer((SERVER_HOST, SERVER_PORT), MapHandler)
    print(f"Mappa pronta: apri http://localhost:{SERVER_PORT} nel browser. Ctrl+C per fermare.")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer della mappa fermato.")
    finally:
        server.server_close()
