# Imagen base: Python oficial, version "slim" (ligera)
FROM python:3.12-slim

# PYTHONUNBUFFERED: los print salen al momento en "docker logs" (sin esperar a llenar un buffer)
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

# Primero solo las dependencias: si no cambian, Docker reutiliza esta capa y el build es mucho mas rapido
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Despues el codigo
COPY renfe_collector.py db.py mapa.py geo.py ./
COPY sample/ sample/

CMD ["python", "renfe_collector.py"]
