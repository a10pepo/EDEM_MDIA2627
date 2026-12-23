# Entregable Docker

El objetivo de este ejercicio es construir una imagen Docker que reciba dos números como parámetros y muestre el resultado de su suma.

## Construcción de la imagen

```bash
docker build -t pysum .
```

## Ejecución del contenedor

```bash
docker run pysum 3 4
```

Resultado:

```text
Sum: 7
```

## Docker Hub

La imagen está disponible en:

https://hub.docker.com/r/clopsor/pysum

Para ejecutarla directamente:

```bash
docker run clopsor/pysum:latest 3 4
```