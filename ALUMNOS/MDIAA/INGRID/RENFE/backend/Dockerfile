# =============================================================================
# FASE 5 - Imagen del backend (FastAPI)
# Construir (desde RENFE/):  docker build -t renfe-backend ./backend
# =============================================================================
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY *.py ./

RUN useradd --create-home --uid 1000 appuser
USER appuser

ENV MAX_POSITION_AGE_SECONDS=300 \
    ALERT_DISTANCE_METERS=1000

# Puerto en el que escucha la API dentro del contenedor
EXPOSE 8000

# uvicorn es el servidor web que ejecuta la aplicacion FastAPI.
# 0.0.0.0 = aceptar conexiones de fuera del contenedor (no solo de si mismo)
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]