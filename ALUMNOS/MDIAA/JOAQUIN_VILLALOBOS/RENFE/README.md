# RENFE — Alerta de proximidad entre trenes

> Las posiciones son datos operativos orientativos (pueden tener retraso o imprecisión GPS).
> Este proyecto **no** es un sistema de seguridad ferroviaria: las alertas son informativas.

## Cómo funciona (en sencillo)

![El viaje de un dato: Renfe → colector → base de datos → API → nginx → navegador](docs/arquitectura.svg)

Como en un restaurante, cada pieza tiene un único trabajo: Renfe es el **proveedor**, el colector el **cocinero**, la base de datos la **despensa**, la API el **camarero**, nginx el **portero** y el navegador la **sala**. Las cuatro piezas del recuadro son este proyecto y se levantan juntas con `docker compose up`.

**El viaje de un dato.** Renfe publica cada 15 s la posición de los trenes en un JSON. El **colector** (`renfe_collector.py`, un programa en Python dentro de Docker) es el ETL del proyecto y tiene las reglas de negocio. En cada vuelta sigue siempre el mismo orden: extrae el JSON, limpia los datos, compara cada pareja de trenes para detectar **alertas** y lo guarda todo en **PostgreSQL**. La **API** (FastAPI) lee de la base de datos y responde a lo que le preguntan, con la misma regla de alerta que el colector (`geo.py`). **nginx**, un servidor web ligero y estándar, entrega la página al navegador y le pasa sus preguntas a la API. El **navegador** pinta el mapa y vuelve a preguntar cada 5 s. Cada pieza hace una sola cosa: si una falla, las demás siguen, y el navegador nunca toca la base de datos.

**El colector (el cocinero).** Es un programa de Python que repite cuatro pasos cada 15 segundos:

1. **Pedir:** descarga de Renfe la posición de todos los trenes (un GET a su URL pública).
2. **Limpiar:** descarta los datos que no sirven y quita los repetidos.
3. **Decidir:** mide la distancia en línea recta de cada pareja de trenes, una sola vez por pareja, como un saludo entre amigos: con 7 personas salen 21 saludos, no 42. Si están a menos de **4.000 m** hay alerta, salvo que estén a menos de 1 m: entonces es el mismo tren repetido en los datos.
4. **Guardar:** mete posiciones y alertas en la base de datos. Ahí termina su trabajo; la API, nginx y la web solo leen lo que dejó.

**¿Por qué 4.000 m y no los 1.000 m del enunciado?** Un AVE a 300 km/h necesita unos 3-4 km para frenar en emergencia, y además recorre más de 1 km entre dos lecturas de Renfe (cada 15 s). Con 1.000 m la alerta llegaría cuando ya no se puede frenar. En una lectura real, pasar de 1.000 a 4.000 m subió las alertas de 2 a 7, así que no satura. Para volver al valor del enunciado basta con poner `ALERT_DISTANCE_METERS=1000` en el `.env`, sin tocar el código.

**Falsas alertas.** Renfe no publica el origen, el destino ni el sentido de cada tren, ni por qué vía circula. Por eso no se pueden descartar dos trenes que se cruzan en sentidos contrarios por vías distintas, ni dos trenes parados en la misma estación: también dan alerta aunque no haya peligro. Ver [Limitaciones](#limitaciones-conocidas) y [Mejoras](#mejoras-recomendadas-no-implementadas).

**La base de datos (la despensa).** Es un PostgreSQL en su propio contenedor que guarda dos tablas: `train_positions` (una fila por tren y lectura) y `train_alerts` (una fila por pareja demasiado cerca).

- **Solo escribe el colector.** La API únicamente lee, y la web nunca toca la base de datos: le pide los datos a la API.
- **Los datos sobreviven** a reinicios y apagados porque viven en un volumen de Docker (`db_data`). Solo se borran con `docker compose down -v`.
- **Se protege sola de duplicados:** una regla impide guardar dos veces el mismo tren con la misma hora de foto. Si Renfe no ha actualizado y el colector lee la misma foto otra vez, se queda la primera y la copia se descarta.
- **Todo o nada:** cada lectura se guarda entera o no se guarda.
- **Índices**, como los de un libro, para encontrar rápido la última posición de cada tren entre millones de filas.
- **Mejora pendiente:** darle a la API un usuario de solo lectura. Hoy usa el mismo que el colector y, aunque no escribe, podría hacerlo.

**La API (el camarero).** Es un programa de Python con FastAPI, en su propio contenedor. Recibe preguntas de la web (o de cualquiera, con `curl` o Swagger), busca los datos en la despensa y los devuelve en JSON. No calcula alertas nuevas ni guarda nada.

- **Su carta son 5 endpoints:** posiciones, alertas, un tren, la distancia entre dos trenes y su estado (`/health`). Se pueden probar en `localhost:8000/docs` (Swagger).
- **Una sola regla:** `/getDistancia` usa la misma regla de alerta que el colector (`geo.py`), así que nunca se contradicen.
- **Si algo falla, lo explica con un código HTTP:** 404 (no existe), 409 (posición anticuada), 422 (pregunta mal hecha) o 503 (base de datos caída). No se cae: cuando vuelve la base de datos, sigue funcionando sola.
- **Datos recientes:** solo da por buena una posición de menos de 2 minutos.

**nginx (el anfitrión).** Es la única puerta de entrada (`localhost:8080`) y no tiene lógica de negocio: te recibe, te sienta y pasa tu pedido al camarero. Hace dos cosas: entrega los ficheros de la web y reenvía a la API todo lo que empieza por `/api/`. El navegador nunca ve la API ni la base de datos. Si la API se cae, nginx sigue entregando la página, y la web muestra una banda roja en vez de un error en blanco.

**La web (la sala; técnicamente, el cliente de la API).** Son tres ficheros: `index.html` (la estructura), `styles.css` (el aspecto) y `app.js` (el comportamiento). Se ejecutan **en tu navegador**, no en Docker. Cada 5 s pide posiciones y alertas, porque no se sabe en qué segundo publica Renfe y así cada foto nueva se detecta enseguida; si no ha cambiado nada, no repinta. Los trenes se deslizan de una posición a la siguiente en vez de saltar. Si la API se cae, se quedan los últimos trenes atenuados junto a una banda roja: se ve lo último que se supo, pero queda claro que no está actualizado. El mapa de fondo lo dibuja Leaflet con un mapa de Esri: nuestro código solo pinta encima los trenes, las alertas y el panel.

**Docker (las recetas).** Cada pieza tiene su `Dockerfile`, la receta de lo que lleva dentro: versión de Python, librerías y ficheros. Con ella se construye una **imagen** (el plato envasado), y una imagen en marcha es un **contenedor** (el plato servido). Así el proyecto funciona igual en cualquier PC: solo hace falta Docker, no Python ni PostgreSQL.

**Docker Compose (el encargado).** `docker-compose.yml` dice qué piezas hay y cómo se conectan: servicios, volumen de datos, puertos (solo accesibles desde tu PC) y configuración del `.env`. Con `docker compose up` lo levanta todo y respeta el orden: el colector y la API esperan a que la base de datos esté lista (*healthcheck*).

**Los tests (el inspector).** 88 tests unitarios comprueban cada pieza por separado, incluidos los casos límite, como dos trenes a exactamente 1.000 m con umbral de 1.000 m. Usan datos simulados, sin internet ni base de datos real, así que siempre dan el mismo resultado y tardan menos de un segundo. Se comprobó que detectan errores de verdad: cambiar «menor que» por «menor o igual» pone 4 en rojo. No hay tests del flujo completo.

## Inicio rápido

```bash
cp .env.example .env          # y cambia DB_PASSWORD
docker compose up --build
```

- **Aplicación: <http://localhost:8080>**
- API y Swagger: <http://localhost:8000/docs>
- Mapa de prueba (prototipo): `output/mapa.html`.

## Arquitectura

| Fichero / servicio | Qué hace |
|---|---|
| `renfe_collector.py` | Bucle: descarga el feed, valida, deduplica, calcula alertas, guarda en SQL y genera el mapa |
| `db.py` | Conexión a PostgreSQL (por variables de entorno) y guardado de cada lectura en una transacción |
| `geo.py` | Haversine, compartido por el colector y la API |
| `mapa.py` | Mapa rápido con `folium` → `output/mapa.html` |
| `api/main.py` | Backend FastAPI de solo lectura (Fase 5) |
| `sql/init.sql` | Tablas `train_positions` y `train_alerts` con índices |
| servicio `db` | PostgreSQL 16 con volumen `db_data` (persistencia) y *healthcheck* |
| servicio `collector` | Imagen del `Dockerfile`; arranca solo cuando la BD está *healthy* |
| servicio `api` | Imagen de `api/Dockerfile`; Swagger en `localhost:8000/docs`; *healthcheck* sobre `/health` |
| `web/` | Frontend: `index.html`, `styles.css`, `app.js` (Leaflet) y `nginx.conf` |
| servicio `web` | nginx en `localhost:8080`: sirve el frontend y reenvía `/api/*` a la API |

Especificación de las fases 5 y 6: [`docs/especificacion.md`](docs/especificacion.md).

## Datos de origen

- Feed JSON (GTFS Realtime): <https://gtfsrt.renfe.com/vehicle_positions_LD.json>
- Se actualiza aprox. cada 15 s.

### Mapeo de campos

| Campo propio | Ruta en el JSON | Obligatorio |
|---|---|---|
| `vehicle_id` | `entity[].vehicle.vehicle.id` (número de tren) | Sí |
| `latitude` | `entity[].vehicle.position.latitude` | Sí |
| `longitude` | `entity[].vehicle.position.longitude` | Sí |
| `trip_id` | `entity[].vehicle.trip.tripId` (nº tren + variante + fecha) | No |
| `stop_id` | `entity[].vehicle.stopId` (próxima parada / parada actual) | No |
| `current_status` | `entity[].vehicle.currentStatus` | No |
| `route_id` | — no viene en el feed, se guarda `NULL` | No |
| `position_timestamp` | `header.timestamp` (único para todo el feed) | — |
| `received_at` | hora UTC del colector al recibir la respuesta | — |

## Ejecución en local, sin Docker (Fase 1)

```bash
pip install -r requirements.txt
python renfe_collector.py                      # bucle cada 15 s, sin SQL (no hay DB_HOST)
```

Variables de entorno:

| Variable | Por defecto | Uso |
|---|---|---|
| `ALERT_DISTANCE_METERS` | `4000` | Umbral de alerta en metros (alerta si distancia **<** umbral). El enunciado pide 1000; ver [por qué 4.000 m](#cómo-funciona-en-sencillo) |
| `POLL_INTERVAL_SECONDS` | `15` | Segundos entre lecturas (mínimo 15) |
| `RUN_ONCE` | `false` | `true` → una sola lectura y termina |
| `RENFE_SAMPLE_FILE` | — | Si se define, lee ese JSON local en vez de la API (sin conexión) |
| `MAP_OUTPUT` | `output/mapa.html` | Ruta del mapa (vacío = no se genera) |
| `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` | — | Conexión a PostgreSQL. Si no hay `DB_HOST`, no se guarda en SQL |

Ejemplos (PowerShell):

```powershell
$env:ALERT_DISTANCE_METERS = "500"; python renfe_collector.py
$env:RENFE_SAMPLE_FILE = "sample/vehicle_positions_sample.json"; $env:RUN_ONCE = "true"; python renfe_collector.py
```

### Ejemplo sin conexión

`sample/vehicle_positions_sample.json` es una respuesta **anonimizada** (ids `T000x`, paradas `S000x`) con casos de prueba:
dos trenes a ~500 m (generan alerta con el umbral por defecto), un tren duplicado, dos trenes en el mismo punto,
un tren sin `stopId`, uno sin posición, uno con latitud fuera de rango y uno con latitud en texto.

Salida esperada con el umbral por defecto (4000 m; con 1000 m sale lo mismo):

```
9 leídos, 5 válidos, 3 descartados, 1 duplicados
1 alertas con umbral 4000.0 m (1 pares ignorados por estar en el mismo punto)
ALERTA  T0001 <-> T0002  500.4 m
```

Con `ALERT_DISTANCE_METERS=400` la misma pareja ya **no** genera alerta.

### Errores controlados

- Error de red, timeout o HTTP 4xx/5xx → se muestra el error y se reintenta en la siguiente lectura.
- Error de base de datos → se deshace la transacción de esa lectura y se reconecta.
- Respuesta que no es JSON, vacía o sin `entity` → "No hay trenes en la respuesta".
- `header.timestamp` ausente → `position_timestamp` queda vacío.

## Docker (Fase 2): solo la imagen del colector

```bash
docker build -t renfe-collector .
docker run --rm -e ALERT_DISTANCE_METERS=500 -e RUN_ONCE=true renfe-collector
docker run --rm -e RENFE_SAMPLE_FILE=sample/vehicle_positions_sample.json -e RUN_ONCE=true renfe-collector
```

Sin `DB_HOST` la imagen funciona sola (sin SQL), sin depender del Python del host.

## Docker Compose (Fases 3 y 4): colector + PostgreSQL

```bash
docker compose up --build -d          # levanta todo
docker compose logs -f collector      # ver lecturas y alertas en vivo
docker compose down                   # parar (los datos se conservan en el volumen)
docker compose down -v                # parar y BORRAR los datos
```

**Cambiar el umbral:** edita `ALERT_DISTANCE_METERS` en `.env` y ejecuta `docker compose up -d` (recrea el colector).

**Consultar la base de datos:**

```bash
docker compose exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

```sql
SELECT vehicle_id_a, vehicle_id_b, distance_meters, threshold_meters, received_at
FROM train_alerts ORDER BY received_at DESC LIMIT 10;
```

Desde un cliente gráfico (extensión PostgreSQL de VS Code, DBeaver...): host `localhost`, puerto `5434`
(`DB_HOST_PORT`), base `renfe`, usuario `renfe`, contraseña la de `DB_PASSWORD` en tu `.env`.
El puerto se publica solo en `127.0.0.1`, así que no es accesible desde otros equipos de la red.

> `sql/init.sql` solo se ejecuta cuando el volumen está vacío. Si cambias el esquema: `docker compose down -v`.

### Ejemplo de alerta (real, guardada en SQL cuando el umbral era 1000 m)

```
 vehicle_id_a | vehicle_id_b | distance_meters | threshold_meters |  received_at
--------------+--------------+-----------------+------------------+------------------------
 04181        | 18036        |           129.5 |             1000 | 2026-11-12 17:40:44+00
```

### Decisiones del esquema SQL

- **Fechas:** `TIMESTAMPTZ` en todas las columnas de hora. Se guardan en UTC y PostgreSQL las muestra en la zona de quien consulta; sin ambigüedad con el cambio de hora.
- **Deduplicación de posiciones:** `UNIQUE (vehicle_id, position_timestamp)`. Si Renfe no ha actualizado y leemos el mismo pantallazo dos veces, la segunda no inserta nada (`ON CONFLICT DO NOTHING`).
- **Deduplicación de alertas:** el colector guarda siempre el id menor como `vehicle_id_a` (`CHECK vehicle_id_a < vehicle_id_b`), así A-B y B-A son la misma pareja; `UNIQUE (vehicle_id_a, vehicle_id_b, position_timestamp)`.
- **Índices:** `(vehicle_id, received_at DESC)` para la posición más reciente de un tren; `received_at DESC` en posiciones y alertas para listar lo más reciente.
- **`raw_payload` JSONB:** se guarda el tren tal cual vino, por si el esquema del feed cambia o hay que revisar un caso.
- Cada lectura se guarda en una sola transacción: entera o nada.

## Mapa de prueba

**Especificación de estilo:** oscuro tipo panel de control. Mapa base gris oscuro (Esri Dark Gray, sin API key),
trenes en cian `#22d3ee`, trenes en alerta en rojo `#ff3b5c` y más grandes, línea discontinua roja entre cada pareja en alerta.
Panel con nº de trenes, alertas, umbral, lista de alertas (de más cercana a más lejana), horas y aviso de datos orientativos.
En móvil el panel pasa a la parte inferior.

Es un HTML estático generado por el colector (no lee la base de datos). Fue el prototipo del estilo; la aplicación real es el frontend de la Fase 6 (`localhost:8080`).

## Backend FastAPI (Fase 5)

Servicio `api` en su propio contenedor. Solo **lee** la base de datos (la escribe el colector).
Documentación interactiva en <http://localhost:8000/docs>.

| Endpoint | Devuelve | Errores |
|---|---|---|
| `GET /getAlertas?limit=50&desde=<ISO>` | Alertas de más recientes a más antiguas (`limit` 1–500) | 422 parámetros inválidos |
| `GET /getTren/{id}` | Última posición del tren, su antigüedad y si es reciente | 404 no existe |
| `GET /getDistancia/{id1}/{id2}` | Distancia actual en metros, umbral y si generaría alerta | 404 no existe · 409 posición no reciente · 422 mismo tren |
| `GET /getPosiciones` | Última posición de cada tren reciente y si está en alerta (para el frontend) | — |
| `GET /health` | Estado de la BD y si hay datos recientes | 503 |

Si la base de datos no responde, todos los endpoints devuelven **503** `{"detail": "Base de datos no disponible"}` y se recuperan solos al volver.

| Variable | Por defecto | Uso |
|---|---|---|
| `API_HOST_PORT` | `8000` | Puerto de tu PC para la API |
| `FRESHNESS_SECONDS` | `120` | Una posición es "reciente" si tiene menos de esta antigüedad (`received_at`) |
| `ALERT_DISTANCE_METERS` | `4000` | Mismo umbral que el colector (para `would_alert`) |

```bash
docker compose logs -f api          # peticiones y errores de la API
curl "localhost:8000/getDistancia/18770/18777"
```

## Frontend (Fase 6)

<http://localhost:8080>. Generado con ayuda de IA (Claude) y revisado; estilo "centro de control nocturno" descrito en [`docs/especificacion.md`](docs/especificacion.md).

**Cómo funciona**
- `nginx` sirve `web/` y reenvía `/api/*` a `api:8000`. El navegador solo habla con nginx: nunca ve la base de datos ni sus credenciales, y no hace falta CORS.
- `app.js` pide `/api/getPosiciones` y `/api/getAlertas` cada 5 s. Renfe actualiza cada ~15 s, pero preguntando cada 5 s cada lectura nueva se detecta con poco retraso y la animación no va a tirones. Si la lectura no ha cambiado, no se repinta nada.
- **Movimiento animado:** al llegar una lectura nueva, cada tren sale desde donde se está dibujando y llega a su nueva posición justo cuando toca la siguiente lectura (interpolación lineal con `requestAnimationFrame`). Se pinta una lectura "por detrás", así que el tren está siempre en movimiento, sin saltos. Va en línea recta, no por la vía.
- Trenes nuevos aparecen con fundido; los que salen del feed se desvanecen. Los ~150 puntos se dibujan en `<canvas>` (`preferCanvas`) para que la animación sea fluida.
- Trenes en alerta: rojos, más grandes y con halo pulsante (no se distinguen solo por el color), unidos por una línea discontinua con la distancia.
- Panel: nº de trenes, alertas de la última lectura, umbral, alertas de la última lectura (de más cercana a más lejana) y parejas de los últimos 30 min. Clic en una alerta → el mapa encuadra la pareja. Clic en un tren → ficha con `/api/getTren/{id}`.
- Horas en hora peninsular (`Europe/Madrid`).

**Estados**

| Situación | Qué se ve |
|---|---|
| API caída | Banda roja "Servicio no disponible · reintentando", punto rojo; se recupera sola |
| Última lectura con más de `FRESHNESS_SECONDS` | Banda ámbar "Sin datos recientes · última lectura hace X", trenes atenuados |
| Sin alertas | "Sin alertas en la última lectura" |

**Escritorio:** mapa + panel lateral derecho. **Móvil (< 768 px):** mapa completo + panel inferior que se despliega al tocar la cabecera.

## Supuestos y decisiones

- **Validación:** se descarta un tren si falta `vehicle_id`, latitud o longitud, si no son numéricas o si están fuera de rango (lat ±90, lon ±180). Los campos opcionales que falten se guardan vacíos.
- **Duplicados:** el feed repite el mismo `vehicle_id` varias veces (con distinto `tripId` y la misma posición). Se conserva solo la primera aparición.
- **Mismo punto:** los pares de trenes distintos a menos de 1 m (`MISMO_PUNTO_M`) se consideran el mismo tren físico (doble composición, cambio de número...) y no generan alerta.
- **Una sola regla de alerta:** Haversine, el umbral estricto y la regla del mismo punto viven en `geo.py`. Los usan el colector y `/getDistancia`, así que nunca pueden dar respuestas distintas.
- **Hora de la posición:** el feed solo trae una hora global (`header.timestamp`), así que todos los trenes de una lectura comparten la misma hora de posición.

## Tests

88 tests unitarios con `pytest` en `tests/`. No necesitan base de datos ni internet: la API se prueba sustituyendo las consultas por una BD falsa en memoria, y el feed de Renfe por respuestas simuladas.

```bash
docker compose --profile test run --rm tests        # sin instalar nada en tu PC (no arranca con "docker compose up")
```

| Fichero | Qué comprueba |
|---|---|
| `test_geo.py` | Haversine con distancias conocidas (Madrid–Barcelona ~505 km, 1° de latitud ~111 km, simetría, meridiano 180) y la regla de alerta (estrictamente menor, mismo punto) |
| `test_collector.py` | Validación (campos que faltan, rangos, texto y booleanos en vez de números), deduplicación, hora del header, alertas (umbral estricto y configurable, cada pareja una vez, nunca consigo mismo, id menor en "a"), errores de la fuente (HTTP, JSON inválido, sin red, timeout) y modo sin conexión |
| `test_api.py` | Swagger, los 5 endpoints, 404/409/422, límites de `getAlertas`, que la API aplique la misma regla que el colector y **503 en todos los endpoints** si la BD falla |

Se comprobó que los tests detectan fallos reales: cambiar `<` por `<=` en el umbral o aceptar booleanos como coordenadas pone 4 tests en rojo.

## Limitaciones conocidas

- **Falsas alertas:** el feed no trae origen, destino, sentido ni vía. Dos trenes que se cruzan en sentidos contrarios por vías distintas, o que están parados en la misma estación, generan alerta aunque no haya peligro. Con 4.000 m hay más casos de este tipo que con 1.000 m.
- **No es una alerta de seguridad real:** Renfe actualiza cada ~15 s y un AVE recorre más de 1 km en ese tiempo. La seguridad real la dan los sistemas de señalización de la vía (ERTMS, ASFA).
- Haversine supone una Tierra esférica (error < 0,5 %, despreciable frente al error GPS).
- Ignorar los pares a menos de 1 m podría ocultar un caso real de dos trenes distintos en el mismo punto.
- **`header.timestamp` va 1 h por detrás** de la hora real (p. ej. `13:33:24Z` en una lectura recibida a las `14:33:33Z`, en noviembre). Lo más probable es que Renfe publique la hora peninsular como si fuera UTC (no se ha comprobado en horario de verano). No se corrige a mano para no inventar datos: `position_timestamp` se guarda tal cual y todo lo que depende de "reciente" usa `received_at`, la hora del colector.
- **Crecimiento de la base de datos:** ~110.000 posiciones al día (~60 MB/día, sobre todo por `raw_payload`): 1,1 GB en 18 días. No hay borrado automático (ver mejoras).

## Mejoras recomendadas (no implementadas)

- **Retención:** borrar posiciones de más de N días (por ejemplo, una tarea diaria en el colector) o guardar `raw_payload` solo en una muestra.
- **Usuario de solo lectura** en PostgreSQL para la API (hoy usa el mismo usuario que el colector, que puede escribir).
- **Reducir falsas alertas:**
  - **Ambos parados:** el feed sí dice si cada tren está parado en una estación (`current_status = STOPPED_AT`). Si los dos lo están, no hay peligro.
  - **¿Se acercan o se alejan?** Comparar la distancia de la pareja con la de la lectura anterior y alertar solo si se acercan.
  - **Origen, destino y sentido:** cruzar el `trip_id` con el horario oficial de Renfe (GTFS estático) o deducir el sentido por la paridad del número de tren. Aun así no se sabría la vía.
  - **Umbral por tipo de tren** (AVE, Alvia, Media Distancia...) con `flotaLD.json`: un tren lento necesita menos distancia para frenar.
- **Integridad del CDN:** añadir `integrity` (SRI) a los `<script>`/`<link>` de Leaflet.
- **Mapa folium del colector:** ya es redundante con el frontend; se puede desactivar con `MAP_OUTPUT=` vacío.
