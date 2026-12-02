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

## Fase 1 — Collector robusto ✅

- [x] 1.1 Configurazione da variabili d'ambiente con `load_settings()` → `Settings`: `ALERT_DISTANCE_METERS` (500), `POLL_INTERVAL_SECONDS` (15, minimo 15), `MAX_POSITION_AGE_SECONDS` (300), `SOURCE_FILE`, `LOG_LEVEL`, `DB_*`. Un valore sbagliato ferma l'avvio con un messaggio chiaro (`ConfigError`)
- [x] 1.2 HTTP robusto: `timeout=10`, `raise_for_status()`. Ogni problema (HTTP, timeout, rete, JSON non valido, `trenes` assente) diventa un `FetchError`: il giro viene saltato con un log, senza chiudere il programma. Con una lista vuota il collector scrive un WARNING e continua
- [x] 1.3 Validazioni nuove: `mat` mancante, coordinate non numeriche, `time` mancante, posizione troppo vecchia. L'età si misura rispetto alla posizione **più recente del feed** e non all'ora del PC, così funziona anche offline. Sul feed reale il ritardo è di 6 s in mediana, 43 s al 90° percentile e 274 s al massimo: 300 s scarta solo le anomalie
- [x] 1.3b Unità multiple: `split_units()`. Due record che condividono un'unità sono lo stesso convoglio e si tiene il più recente. Nel DB c'è la nuova colonna `units TEXT[]`. Dal vivo: "stesso convoglio (duplicato): 1", e l'avviso falso a 0 m è sparito
- [x] 1.4 Gli avvisi contengono `lat_a, lon_a, lat_b, lon_b, position_time_a, position_time_b`, oltre a soglia, distanza e ora. Le colonne sono aggiunte a `alerts` con `ADD COLUMN IF NOT EXISTS`, senza perdere i dati vecchi
- [x] 1.5 `connect_with_retry()`: backoff 1, 2, 4, 8, 16, 30 s, sia all'avvio sia quando la connessione si rompe a metà (`run_cycle_safely()`)
- [x] 1.6 Modalità offline con `SOURCE_FILE`. ⚠ Anche in offline i dati finiscono nel DB configurato: per i test usare un `DB_NAME` separato (da sistemare in Fase 3)
- [x] 1.7 `logging` con riepilogo di una riga per giro. Ogni treno a livello DEBUG, gli avvisi a WARNING. stdout in UTF-8 con line buffering, così in Docker i log escono subito. All'avvio compare la nota "NON è un sistema di sicurezza"
- [x] 1.8 `main()` sotto `if __name__ == "__main__":`
- [x] 1.9 `classify_pair`, caso 3: "direzioni opposte tra X e Y (binario non determinabile)"
- [x] Extra: l'attesa tra i giri sottrae la durata del giro stesso, così il ritmo resta di 15 s veri

**Test (pytest, `tests/unit/`): 60 test, tutti verdi. Si lanciano con `.venv\Scripts\python -m pytest`**
- [x] `test_geo.py`: stesso punto = 0, Madrid Atocha–Barcellona Sants ≈ **502 km** (il "483" scritto prima nel PLAN era sbagliato), simmetria, 200 m
- [x] `test_config.py`: valori di default, valori dalle variabili d'ambiente, valori vuoti, password mancante, 7 valori non validi
- [x] `test_parser.py`: casi limite con un motivo di scarto preciso per ciascuno, lista vuota o assente, coordinate non numeriche, limite di età (300 s valido, 301 s scartato), unità multiple, campione reale senza unità ripetute
- [x] `test_alerts.py`: distanza esattamente uguale alla soglia → nessun avviso, soglia ± 1 m, n·(n−1)/2 confronti senza coppie ripetute né treni confrontati con se stessi, campi obbligatori dell'avviso, soglia da variabile d'ambiente (100000 / 1), il convoglio non produce avvisi con se stesso
- [x] `test_classify.py`: i 6 casi più quello con le stazioni mancanti
- [x] `test_fetch.py`: HTTP simulato (404/500/503, timeout, rete, JSON non valido, forma sbagliata, presenza del timeout), file offline (ok, mancante, rotto), il ciclo sopravvive a FetchError, bug e DataError (rollback), si ricollega dopo un OperationalError, sequenza di backoff, `run_once` offline completo
- [x] Copertura: **82%** del file. Le funzioni pure sono coperte al 100%; mancano solo il codice del DB e `main`, che si testano con l'integrazione in Fase 3
- [x] I test hanno trovato un **bug vero**: in `requests` il JSON non valido è anche una `RequestException`, quindi veniva segnalato come "errore di rete". Corretto riordinando gli `except`

**Prove dal vivo (Docker + API reale):**
- [x] Le tabelle vecchie vengono aggiornate al primo avvio (colonne nuove presenti, dati vecchi intatti)
- [x] `docker restart renfe-postgres` durante l'esecuzione: compare il log "Connessione al database persa… mi ricollego", la connessione si ripristina entro lo stesso giro, e dal giro dopo i salvataggi riprendono. Si perdono solo i dati del giro in corso
- [x] `ALERT_DISTANCE_METERS=mezzo` → "ERRORE di configurazione…" ed exit 1
- [x] Offline con soglia 5 km: 97 treni letti, 96 validi, 10 avvisi

---

## Fase 2 — Dockerfile del collector ✅

- [x] 2.1 `collector/Dockerfile`: `python:3.12-slim`, `PYTHONUNBUFFERED=1`, prima le dipendenze e poi il codice (così la cache della build resta valida), utente non root `collector` (uid 1000). Immagine da 200 MB
- [x] 2.2 `collector/.dockerignore` (cache, `.env`, venv)
- [x] 2.3 I comandi `docker build` e `docker run`, compresa la modalità offline con `-v data:/app/data`, sono in testa al `Dockerfile`. Vanno riportati nel README in Fase 8
- [x] Extra: gestione di **SIGTERM**. `docker stop` non manda Ctrl+C, quindi prima il container veniva chiuso senza chiudere la connessione al DB. Ora esce pulito (exit 0, "Collettore fermato.")

**Test eseguiti (verso il DB di test `renfe_test`, creato apposta per non sporcare `renfe`):**
- [x] `docker build` va a buon fine. Nel container ci sono Python 3.12.16 e l'utente `uid=1000(collector)`, nessuna dipendenza dal Python dell'host
- [x] Senza `DB_PASSWORD` → "ERRORE di configurazione…" ed exit 1
- [x] Offline (`SOURCE_FILE`, soglia 5000, giro ogni 30 s): le variabili vengono lette e il log riporta 97 treni letti, 96 validi e 10 avvisi
- [x] API reale: 100 treni validi, 2 avvisi, 100 posizioni salvate
- [x] Con un host del DB inesistente il container resta `running` e ritenta con backoff. `docker stop` lo chiude con exit 0
- [x] `docker stop` durante il funzionamento normale: "Collettore fermato." e "Connessione al database chiusa."
- [x] I 60 test unitari sono ancora verdi

**Nota:** i log dentro il container sono in ora UTC (l'immagine slim non ha i fusi orari). Se serve, si può sistemare in Fase 4 con il pacchetto `tzdata` e `TZ=Europe/Madrid`.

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
