# pysum

Imagen Docker que recibe dos números como parámetros e imprime su suma.

## Ficheros

- `sum.py`: script de Python que suma los dos números recibidos.
- `Dockerfile`: imagen basada en `python:3.12-slim` con el script como `ENTRYPOINT`.

## Construir la imagen

```
docker build -t pysum .
```

## Ejecutar el contenedor

```
docker run pysum 3 4
```

Salida:

```
Sum: 7
```

## Captura

![Ejecución del contenedor](captura.png)
