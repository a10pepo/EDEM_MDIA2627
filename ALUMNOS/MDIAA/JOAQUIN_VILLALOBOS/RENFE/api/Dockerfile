# Backend FastAPI. Se construye desde la RAIZ del proyecto (context: .) para poder copiar geo.py, que comparte con el colector
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

COPY api/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY geo.py api/main.py ./

# La API solo lee: no necesita ser root. Si alguien la explotara, tendria los minimos permisos
RUN useradd --system --no-create-home api
USER api

EXPOSE 8000

# Docker marca el contenedor como "healthy" cuando /health responde 200 (el frontend esperara a eso)
HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health', timeout=2)"

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
