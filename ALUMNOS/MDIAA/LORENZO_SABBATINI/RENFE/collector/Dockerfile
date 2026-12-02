# =============================================================================
# Dockerfile del collector: un'immagine con Python + le librerie + il nostro
# script. Così il collector gira uguale su qualsiasi PC, senza dipendere dal
# Python installato sul computer.
#
# Costruire l'immagine (dalla cartella RENFE):
#   docker build -t renfe-collector ./collector
#
# Avviarla collegata al Postgres di docker compose (rete "renfe_default"):
#   docker run --rm --network renfe_default `
#     -e DB_HOST=renfe-postgres -e DB_PORT=5432 -e DB_PASSWORD `
#     -e ALERT_DISTANCE_METERS=500 -e POLL_INTERVAL_SECONDS=15 `
#     renfe-collector
#
# Modalità offline (il campione viene "montato" dentro il container):
#   docker run --rm --network renfe_default -v ${PWD}/data:/app/data:ro `
#     -e DB_HOST=renfe-postgres -e DB_PORT=5432 -e DB_PASSWORD `
#     -e SOURCE_FILE=data/flotaLD_sample.json renfe-collector
#
# "-e DB_PASSWORD" senza valore = copia la variabile dal tuo terminale.
# =============================================================================

# Immagine di partenza: Python 3.12 in versione "slim" (piccola, solo l'essenziale).
FROM python:3.12-slim

# PYTHONDONTWRITEBYTECODE: niente file .pyc inutili nel container.
# PYTHONUNBUFFERED: i messaggi escono subito nei log (docker logs), non a blocchi.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Cartella di lavoro dentro il container.
WORKDIR /app

# Prima SOLO requirements.txt e l'installazione: Docker ricorda ("cache") questo
# passaggio, così se cambi solo il codice la build non reinstalla tutto.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Poi il codice.
COPY renfe_collector.py .

# Per sicurezza il programma NON gira come amministratore (root) ma come un
# utente normale creato apposta.
RUN useradd --create-home --uid 1000 collector
USER collector

# Il comando che parte quando il container si avvia.
CMD ["python", "renfe_collector.py"]
