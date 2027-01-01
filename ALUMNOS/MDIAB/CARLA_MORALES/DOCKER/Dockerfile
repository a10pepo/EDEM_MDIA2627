FROM python:3.11-slim
WORKDIR /app
COPY . .
# Utilizamos ENTRYPOINT para que siempre se ejecute sum.py
# y podamos pasarle los números como argumentos al iniciar el contenedor
ENTRYPOINT ["python", "sum.py"]