# PLAN — RENFE: avviso di prossimità tra treni

Obiettivo finale: tutta la soluzione parte con `docker compose up` e mostra una **UI reattiva e
facile da capire**, con i treni in tempo reale e gli avvisi di prossimità ordinati per importanza.

Consegna di riferimento: `PROFESORES/COMUN/RENFE/README.md` (repo a10pepo/EDEM_MDIA2627).

---

## Decisioni prese

| Tema | Decisione |
|---|---|
| Fonte dati | `tiempo-real.largorecorrido.renfe.com/renfe-visor/flotaLD.json` (ha stazione precedente/successiva). Il cambio rispetto a `gtfsrt.renfe.com` va motivato nel README. |
| Frontend | HTML + Leaflet + JS (si riparte da `mappa.html`), servito da nginx. Legge **solo** l'API FastAPI. |
| Avvisi e binari | **Tutte** le coppie sotto soglia diventano avvisi (come chiede la consegna). Ognuno ha un livello: `ALTO` (stesso binario stimato), `BASSO` (binari diversi), `DA_VERIFICARE` (stima impossibile). La UI mette in evidenza gli `ALTO`. |

---

## Fatto finora

- [x] `renfe_collector.py`: polling ogni 15 s, parser, validazioni (coordinate mancanti o fuori range, duplicati), distanza con Haversine, ogni coppia confrontata una volta sola e mai un treno con se stesso, avviso solo se la distanza è `< soglia`, spiegazione della vicinanza (`classify_pair`), salvataggio in Postgres
- [x] Tabelle `train_positions` (deduplicata su `vehicle_id, position_time`) e `alerts`
- [x] `docker-compose.yml` con il solo Postgres 17, volume persistente e password presa dalla variabile d'ambiente
- [x] `renfe_map.py`: mappa Folium lato server che legge il DB (sarà sostituita in Fase 6)
- [x] `verifica_stazioni.sql`: analisi di prev/next station rispetto al GTFS
- [x] `README.md` creato vuoto di proposito: sarà il documento che spiega il progetto (si scrive in Fase 8)

---

## Struttura finale prevista

```
RENFE/
├── README.md  PLAN.md  docker-compose.yml  .env.example  .gitignore
├── collector/   Dockerfile  requirements.txt  renfe_collector.py
├── api/         Dockerfile  requirements.txt  main.py  models.py  db.py
├── frontend/    index.html  app.js  style.css  nginx.conf
├── db/          init.sql  load_stations.py
├── data/        flotaLD_sample.json        (campione per lavorare offline)
├── analysis/    verifica_stazioni.sql
└── tests/       unit/  integration/  fixtures/
```

---

## Fase 0 — Pulizia e basi ✅

- [x] 0.1 Cartelle riorganizzate con `git mv`: `collector/renfe_collector.py`, `analysis/verifica_stazioni.sql`, `frontend/mappa.html`. `api/`, `db/`, `tests/unit/` e `tests/integration/` verranno create nelle loro fasi
- [x] 0.2 `collector/requirements.txt` (`requests==2.34.2`, `psycopg[binary]==3.3.9`) e `requirements-dev.txt` (`pytest==9.2.0`, `pytest-cov==7.1.0`, `responses==0.26.3`, più `folium` finché esiste la mappa provvisoria)
- [x] 0.3 `.env.example` con tutte le variabili documentate. `.gitignore` locale che esclude `.env`, cache e copertura
- [x] 0.4 `vehicle_positions_LD.json` (formato GTFS-RT) eliminato. Al suo posto:
  - `data/flotaLD_sample.json`: snapshot **reale** del 02/12/2026 con 97 treni, di cui 20 fermi e 1 coppia vicina (due treni fermi nella stessa stazione)
  - `tests/fixtures/flotaLD_edge_cases.json`: casi **sintetici** che il feed reale quasi mai contiene: coppia nella stessa direzione a 200 m, treno fermo, coordinate mancanti, coordinate fuori range, duplicato, `mat` mancante, `time` mancante
- [x] 0.5 `mappa.html` spostata in `frontend/` come punto di partenza. `renfe_map.py` resta nella cartella principale fino alla Fase 6 (i percorsi nei commenti sono aggiornati)

**Test eseguiti:**
- [x] `pip install -r requirements-dev.txt` in un venv pulito va a buon fine
- [x] `.env` risulta ignorato da git (`git check-ignore`), `.env.example` no
- [x] `docker compose config` valida il compose
- [x] Il parser attuale sui due campioni: reale 97 → 97 validi e 1 avviso. Edge cases 9 → 5 validi, l'avviso "STESSA DIREZIONE" a 200 m c'è, e coordinate mancanti, fuori range e duplicato vengono scartati
- [ ] ⚠ Il parser attuale **accetta** i treni senza `mat` e senza `time`. Il treno senza `mat` farebbe fallire l'INSERT: si corregge in 1.3
- [x] Con Docker: `docker compose up -d` avvia Postgres e il volume conserva i dati vecchi (4.474 posizioni, 231 avvisi del 12/11). Il collector si collega e salva (99 treni validi, 78 posizioni nuove e 4 avvisi per giro). La mappa provvisoria risponde 200 su `localhost:8000`
- [ ] ⚠ **Problema scoperto con i dati reali:** `mat` può contenere **più unità separate da virgola** (`"121001,121017"`, cioè una doppia composizione). La stessa unità fisica può comparire in due servizi contemporaneamente, per esempio `"121001,121017"` e `"121001"`. Il risultato è un avviso a **0 m tra un treno e se stesso**, che viola la regola "mai confrontare un treno con se stesso". Si corregge in 1.3b. Il caso è aggiunto in `tests/fixtures/flotaLD_edge_cases.json` (TEST10/TEST11)

**Note emerse:**
- In un venv creato nella cartella temporanea, Windows (Smart App Control) blocca la DLL di `psycopg-binary`. Con il Python di sistema funziona. In Docker il problema non c'è
- `print` con "→" e "⚠️" va in errore su una console Windows cp1252: è un motivo in più per passare a `logging` (1.7)

---

## Fase 1 — Collector robusto

- [ ] 1.1 Leggere la configurazione da variabili d'ambiente: `ALERT_DISTANCE_METERS` (default 500), `POLL_INTERVAL_SECONDS` (default 15, minimo 15), `MAX_POSITION_AGE_SECONDS`, `DB_*`
- [ ] 1.2 Rendere le chiamate HTTP robuste: `timeout=10`, `raise_for_status()`, `try/except` intorno a ogni giro. Su errore HTTP, JSON non valido o risposta vuota (`trenes` vuoto) scrive un log e passa al giro successivo, senza chiudersi
- [ ] 1.3 Aggiungere validazioni: scartare i treni senza `mat` (oggi fanno fallire l'INSERT per il `NOT NULL`) e quelli con `time` mancante o troppo vecchio (più di `MAX_POSITION_AGE_SECONDS`). Treni con posizioni vecchie producono avvisi falsi
- [ ] 1.3b Gestire le **unità multiple**: dividere `mat` sulla virgola in un insieme di unità. Se due record condividono almeno un'unità sono lo **stesso convoglio fisico**: si tiene un solo record (quello con il `time` più recente) e non si confrontano mai tra loro. In `train_positions` salvare anche `units TEXT[]`
- [ ] 1.4 Arricchire gli avvisi: coordinate di entrambi i treni, `position_time` di entrambi, soglia e ora di cattura (sono richiesti dalla consegna)
- [ ] 1.5 Gestire la riconnessione al DB: se Postgres cade, ritentare con backoff (1, 2, 4… fino a 30 s) invece di terminare
- [ ] 1.6 Modalità offline: `SOURCE_FILE=data/flotaLD_sample.json` legge il campione invece dell'API
- [ ] 1.7 Usare `logging` (con livello configurabile) al posto di `print`, con un riepilogo di una riga per giro. Configurare l'output in UTF-8, così i caratteri come "→" funzionano anche sulla console Windows
- [ ] 1.8 Mettere il programma principale sotto `if __name__ == "__main__":`, così i test possono importare le funzioni
- [ ] 1.9 Correggere `classify_pair`: oggi "direzioni opposte = binari diversi" è **falso sulle linee a binario unico** (lì è il caso più pericoloso). Fino alla Fase 7 il messaggio diventa "direzioni opposte (binario non determinabile)"

**Test (pytest, `tests/unit/`):**
- [ ] `distance_meters`: stesso punto = 0. Madrid Atocha–Barcellona Sants ≈ 483 km (±1%). Simmetria A→B = B→A
- [ ] `parse_trains` sul campione: scarta coordinate mancanti o fuori range, duplicati, `mat` mancante, posizioni vecchie. `trenes` vuoto o assente → lista vuota
- [ ] `find_alerts`: due treni a distanza **esattamente** uguale alla soglia → nessun avviso. A soglia − 1 m → avviso. Con n treni si fanno esattamente n·(n−1)/2 confronti e nessun treno viene confrontato con se stesso
- [ ] `classify_pair`: un test per ognuno dei 6 casi
- [ ] `fetch_trains_data` con HTTP simulato (`responses`): 500, timeout, JSON non valido → nessuna eccezione esce dal giro
- [ ] Il test della soglia via env: `ALERT_DISTANCE_METERS=100000` sul campione produce avvisi, `=1` non ne produce
- [ ] Copertura ≥ 80% sulle funzioni pure (`pytest --cov`)

**Fatto quando:** `python renfe_collector.py` con `SOURCE_FILE` stampa le posizioni e almeno un avviso, e tutti i test sono verdi.

---

## Fase 2 — Dockerfile del collector

- [ ] 2.1 `collector/Dockerfile`: `python:3.12-slim`, utente non root, `pip install --no-cache-dir -r requirements.txt`, `CMD ["python", "-u", "renfe_collector.py"]`
- [ ] 2.2 `.dockerignore` (venv, `__pycache__`, `.env`, `tests/`)
- [ ] 2.3 Scrivere nel README i comandi `docker build` e `docker run` con le variabili

**Test:**
- [ ] `docker build` va a buon fine. `docker run --rm -e SOURCE_FILE=... -e ALERT_DISTANCE_METERS=...` stampa posizioni e avvisi senza usare il Python dell'host
- [ ] Con il DB irraggiungibile il container non si chiude: logga i tentativi di riconnessione

---

## Fase 3 — Schema SQL

- [ ] 3.1 Spostare lo schema in `db/init.sql`, montato in `/docker-entrypoint-initdb.d/`, come unica fonte di verità. Il collector non crea più le tabelle
- [ ] 3.2 Aggiungere a `train_positions` la colonna `raw_payload JSONB` e `UNIQUE NULLS NOT DISTINCT (vehicle_id, position_time)`. Oggi i `NULL` permettono duplicati
- [ ] 3.3 Allargare `alerts`: `lat_a, lon_a, lat_b, lon_b, position_time_a, position_time_b, severity` (`ALTO` / `BASSO` / `DA_VERIFICARE`), `reason`, `same_track BOOLEAN NULL`, `track_ref TEXT NULL` (questi ultimi verranno riempiti in Fase 7)
- [ ] 3.4 Aggiungere gli indici: `train_positions (vehicle_id, received_at DESC)`, `train_positions (received_at DESC)`, `alerts (detected_at DESC)`
- [ ] 3.5 Creare la tabella `stations (code, name, lat, lon)` caricata dal GTFS Renfe AV/LD con `db/load_stations.py`, così la UI mostra "Madrid-Chamartín" invece di "17000". Questo rende anche ripetibile lo schema `gtfs` usato da `verifica_stazioni.sql`
- [ ] 3.6 Documentare nel README la deduplicazione: posizioni deduplicate sulla coppia treno + ora della posizione. Gli avvisi vengono salvati uno per lettura, e l'API li raggruppa in "episodi"
- [ ] 3.7 Documentare i tipi di data: tutto in `TIMESTAMPTZ` UTC. La conversione all'ora locale avviene solo nella UI

**Test (`tests/integration/`, con Postgres di test via compose):**
- [ ] Inserire due volte la stessa posizione (anche con `position_time` NULL) → 1 sola riga
- [ ] Gli indici esistono (`pg_indexes`) e `EXPLAIN` della query "ultima posizione per treno" li usa
- [ ] `load_stations.py` carica più di 0 stazioni, e i codici visti dal collector esistono in `stations` (≥ 95%)

---

## Fase 4 — Avvio automatico con `docker compose up`

- [ ] 4.1 Servizio `db`: aggiungere `healthcheck` con `pg_isready`
- [ ] 4.2 Servizio `collector`: `build: ./collector`, `depends_on: db: condition: service_healthy`, `restart: unless-stopped`, variabili da `.env`
- [ ] 4.3 Rendere la porta del DB sull'host configurabile (`DB_HOST_PORT`, default 5433): non serve agli altri container, solo per debug
- [ ] 4.4 Documentare nel README come cambiare la soglia (`.env` e poi `docker compose up -d`) e come leggere i log (`docker compose logs -f collector`)

**Test:**
- [ ] Da zero (`docker compose down -v && docker compose up -d`): entro 60 s `SELECT count(*) FROM train_positions` > 0
- [ ] `docker compose restart db`: il collector si riconnette da solo e riprende a scrivere
- [ ] Riavvio dell'intero stack: i dati sono ancora lì (volume)

---

## Fase 5 — Backend FastAPI

- [ ] 5.1 `api/` con FastAPI e pool di connessioni psycopg, configurazione da env. Swagger su `/docs`
- [ ] 5.2 Endpoint obbligatori:
  - `GET /getAlertas?limit=50&severity=ALTO` → avvisi dal più recente, con ID dei treni, coordinate, distanza, soglia e ora
  - `GET /getTren/{id}` → dati e ultima posizione del treno, con i nomi delle stazioni. `404` se non esiste
  - `GET /getDistancia/{trenId1}/{trenId2}` → distanza attuale in metri. `404` se un treno non esiste, `409` se una posizione è più vecchia di `MAX_POSITION_AGE_SECONDS`, `400` se i due ID coincidono
- [ ] 5.3 Endpoint per la UI:
  - `GET /trains` → ultima posizione di ogni treno attivo
  - `GET /trains/{id}/trail?minutes=60` → la scia del treno
  - `GET /alerts/active` → avvisi raggruppati per coppia ("attivo da 4 min"), ordinati per severità e poi per distanza
  - `GET /health` → stato del DB e ora dell'ultimo dato ricevuto (serve alla UI per lo stato "dati vecchi")
- [ ] 5.4 Validare le risposte con modelli Pydantic. Se il DB non risponde → `503` con un messaggio chiaro, senza stack trace
- [ ] 5.5 Aggiungere il servizio `api` al compose, con `depends_on: db (healthy)` e un healthcheck su `/health`

**Test (pytest + `TestClient`, DB di test con dati fixture noti):**
- [ ] Ogni endpoint nel caso normale, confrontato con valori attesi calcolati a mano
- [ ] `getAlertas`: `limit` viene rispettato e l'ordine è decrescente
- [ ] `getTren`: un ID inesistente → 404
- [ ] `getDistancia`: treno inesistente → 404, posizione vecchia → 409, stesso ID → 400, distanza coerente con `distance_meters`
- [ ] DB spento → 503 su tutti gli endpoint dati, e `/health` lo segnala
- [ ] `/docs` e `/openapi.json` rispondono 200

---

## Fase 6 — Frontend (HTML + Leaflet)

Obiettivo: chi apre la pagina capisce in **5 secondi** quanti treni ci sono, se c'è qualcosa di
importante e se i dati sono aggiornati.

- [ ] 6.1 nginx serve `frontend/` e fa da proxy da `/api/*` verso il servizio `api`: niente CORS, e il browser non vede mai il DB
- [ ] 6.2 Layout: mappa a sinistra e pannello laterale a destra. Su mobile il pannello diventa un riquadro in basso
- [ ] 6.3 In cima al pannello, la **barra di stato**: 🟢 "Live · aggiornato 8 s fa" / 🟠 "Dati vecchi (3 min)" / 🔴 "Servizio non disponibile". Sotto, i numeri chiave: treni attivi, avvisi `ALTO`, avvisi `BASSO`, soglia attuale
- [ ] 6.4 **Lista avvisi**: prima gli `ALTO`, poi per distanza. Ogni riga mostra i due treni, la distanza in m, il tratto con i nomi delle stazioni e da quanto è attivo. Cliccando la riga la mappa zooma sulla coppia, con una linea tratteggiata e l'etichetta della distanza
- [ ] 6.5 **Mappa**: un marker per treno. Treni in movimento e fermi hanno colori diversi, e un treno coinvolto in un avviso `ALTO` ha l'alone rosso. Il popup mostra servizio, origine → destinazione, stazione precedente/successiva e ultimo aggiornamento. Cliccando il treno appare la sua scia
- [ ] 6.6 **Ricerca** di un treno per ID o numero di servizio
- [ ] 6.7 **Aggiornamento**: polling ogni 15 s con `fetch`. Si aggiornano solo i marker, senza ricaricare la pagina, e zoom e selezione restano invariati. Il polling si ferma quando la scheda è nascosta (`visibilitychange`)
- [ ] 6.8 **Stati vuoti ed errori**: "Nessun treno negli ultimi 5 minuti", "Nessun avviso: tutto tranquillo", banner di errore con nuovo tentativo automatico
- [ ] 6.9 Legenda sempre visibile. Il livello si legge anche senza colori (icone ⚠/ℹ e testo), per l'accessibilità
- [ ] 6.10 Nel footer fisso, la nota: "Posizioni indicative e possibilmente in ritardo. Non è un sistema di sicurezza ferroviaria."
- [ ] 6.11 Aggiungere il servizio `frontend` al compose (immagine `nginx:alpine`, `depends_on: api`)

**Test:**
- [ ] Smoke test con Playwright (o in alternativa una checklist manuale documentata): la pagina carica, il numero di marker è uguale a quello di `/trains`, cliccando un avviso la mappa zooma
- [ ] Con l'API spenta compare il banner rosso, e quando l'API torna la mappa si riprende da sola
- [ ] Con il DB vuoto compaiono gli stati vuoti, senza errori in console
- [ ] Responsive: 375 px (mobile) e 1440 px (desktop)
- [ ] Test di comprensione: una persona esterna risponde a "quanti avvisi importanti ci sono e dove?" senza spiegazioni

---

## Fase 7 — Stima del "binario fisico" (miglioramento)

### Premesse (da leggere prima di implementare)

1. **Il feed non dice su quale binario è un treno.** Il binario si può solo **stimare**.
2. **Due binari paralleli sono a circa 4–5 m l'uno dall'altro**, mentre l'errore GPS è di 10–50 m. Inoltre i treni fermi hanno le coordinate della stazione, non quelle GPS. Distinguere due binari paralleli **solo dalla geometria è impossibile**: serve combinare linea, numero di binari e direzione.
3. Molte linee spagnole sono **banalizzate** (si può circolare in entrambi i sensi su ogni binario). Quindi "stessa direzione su doppio binario = stesso binario" è **probabile**, non certo.
4. **Efficienza:** con circa 150–300 treni le coppie sono circa 45.000, e Haversine le calcola in pochi millisecondi. Il calcolo della distanza **non è il collo di bottiglia**. La stima del binario costa molto di più del calcolo della distanza. L'ordine giusto è quindi:
   **filtro distanza (economico) → stima binario solo sulle coppie vicine (costosa)**, e non il contrario.

### Sotto-fasi

- [ ] 7.1 **Indice spaziale a griglia**: dividere la mappa in celle di lato pari alla soglia e confrontare solo i treni della stessa cella o di quelle vicine. Si passa da O(n²) a circa O(n): è utile se la soglia resta piccola, e rende il codice pronto a scalare
- [ ] 7.2 **Dati infrastruttura**: scaricare una volta da OpenStreetMap (Overpass o estratto Geofabrik) le vie `railway=rail` della Spagna, con i tag `gauge` (1668 iberico / 1435 AV), `tracks`, `highspeed`, `usage`, `service`, `ref` (numero linea ADIF), `railway:track_ref`. Caricarle in una tabella `rail_segments` → il DB passa all'immagine **PostGIS** (`postgis/postgis:17-3.5`)
- [ ] 7.3 **Map-matching**: per ogni treno trovare il segmento più vicino entro `MATCH_MAX_METERS` (ST_DWithin + KNN `<->`). Usare anche la posizione precedente del treno per scegliere tra segmenti ambigui (scambi, linee parallele) e calcolare la **direzione** dalla sequenza delle posizioni
- [ ] 7.4 **Regole di classificazione** per ogni coppia sotto soglia:

  | Situazione | Esito | Livello |
  |---|---|---|
  | Scartamento diverso, oppure linee diverse non collegate | binari diversi | `BASSO` |
  | Stessa linea, `tracks=1`, **qualsiasi** direzione | stesso binario | `ALTO` |
  | Stessa linea, `tracks≥2`, stessa direzione | stesso binario probabile | `ALTO` |
  | Stessa linea, `tracks≥2`, direzioni opposte | binari diversi probabile | `BASSO` |
  | Entrambi fermi in stazione (coordinate della stazione) | stazione | `BASSO` |
  | Map-matching fallito o ambiguo | non determinabile | `DA_VERIFICARE` (mai nascosto) |

- [ ] 7.5 Per le coppie sullo stesso binario, calcolare anche la **distanza lungo il binario** (`ST_LineLocatePoint`), più significativa di quella in linea d'aria
- [ ] 7.6 Riempire `same_track`, `track_ref` e `severity` in `alerts` ed esporli nell'API e nella UI

**Test:**
- [ ] Unit test su geometrie sintetiche, una per ogni riga della tabella 7.4
- [ ] La griglia (7.1) dà **esattamente** le stesse coppie del doppio ciclo su 1.000 scenari casuali (test di equivalenza)
- [ ] Benchmark: `find_alerts` con 300 treni sotto i 50 ms, map-matching di 300 treni sotto 1 s
- [ ] Validazione manuale: 30 avvisi reali controllati su OSM, con una tabella "stima vs realtà" nel README (precisione degli `ALTO`)

---

## Fase 8 — Documentazione e consegna

- [ ] 8.1 Scrivere `README.md`, il documento di progetto: architettura (con diagramma), configurazione (`.env.example`), avvio con `docker compose up`, un avviso di esempio, limiti dei dati, cambio di fonte, uso dell'AI nel frontend, nota "non è un sistema di sicurezza"
- [ ] 8.2 Aggiungere screenshot della UI
- [ ] 8.3 (Opzionale) Una GitHub Action che esegue `pytest` sui test unitari

**Test finale:** clone pulito del repo, poi `cp .env.example .env` (impostando la password), poi `docker compose up`. Tutto deve funzionare senza altri passaggi manuali.
