# Imagen para ejecutar los tests sin instalar nada en tu PC:  docker compose --profile test run --rm tests
# Instala las dependencias del colector, de la API y de los tests (el codigo se monta como volumen, no se copia)
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

COPY requirements.txt /tmp/req-collector.txt
COPY api/requirements.txt /tmp/req-api.txt
COPY tests/requirements.txt /tmp/req-tests.txt
RUN pip install --no-cache-dir -r /tmp/req-collector.txt -r /tmp/req-api.txt -r /tmp/req-tests.txt

CMD ["pytest", "-q"]
