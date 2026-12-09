# Usamos una imagen ligera que ya incluye Python 3.11.
FROM python:3.11-slim

# Establecemos /app como carpeta de trabajo dentro del contenedor.
WORKDIR /app

# Copiamos suma.py desde nuestro proyecto. El punto indica el destino actual (/app).
COPY suma.py .

# Al iniciar el contenedor, se ejecuta python suma.py con los argumentos que pasemos.
ENTRYPOINT ["python", "suma.py"]