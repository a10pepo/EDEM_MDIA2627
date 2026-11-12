# =============================================================================
# FASES 2 y 3 - Imagen del colector Renfe
# Construir (desde RENFE/):  docker build -t renfe-collector ./collector
# Ejecutar:                  docker run --rm renfe-collector
# =============================================================================

# 1) Imagen base: Linux minimo con Python 3.12 ya instalado
FROM python:3.12-slim

# 2) Ajustes de Python y pip para contenedores
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# 3) Carpeta de trabajo dentro del contenedor
WORKDIR /app

# 4) Primero SOLO las dependencias (aprovecha la cache de capas)
COPY requirements.txt .
RUN pip install -r requirements.txt

# 5) Despues el codigo (todos los .py: colector, base de datos y tests)
COPY *.py ./

# 6) Seguridad: no ejecutar como administrador (root)
RUN useradd --create-home --uid 1000 appuser
USER appuser

# 7) Configuracion por defecto (se puede cambiar con -e al ejecutar)
ENV FEED_URL=https://gtfsrt.renfe.com/vehicle_positions_LD.json \
    ALERT_DISTANCE_METERS=1000 \
    POLL_INTERVAL_SECONDS=30 \
    REQUEST_TIMEOUT_SECONDS=10

# 8) "docker stop" enviara Ctrl+C a Python, para que pare limpiamente
STOPSIGNAL SIGINT

# 9) Lo que se ejecuta al arrancar el contenedor
CMD ["python", "renfe_collector.py"]