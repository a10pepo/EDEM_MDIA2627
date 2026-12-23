#Elegimos la imagen base
FROM python:3.11-slim
# Establecemos el directorio de trabajo dentro de la imagen 
WORKDIR /app
#Copiamos el contenido del contexto (. mi carpeta) al directorio de trabajo
COPY . . 
#Dado que vamos a pasar los numeros como parámetros necesito entrypoint 
# en vez de un CMD, así todo lo que se añada depsués del nombre de la imagen
# se añadierá como argumentos sin eliminar nada. 
ENTRYPOINT ["python", "pysum.py"]