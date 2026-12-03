# Bitácora

## 2026-12-03 — Cierre a la espera de la revisión

**Hecho**
- Contenedores apagados con `docker compose down`, conservando el volumen de datos (1,6 GB, historial desde el 12 de noviembre). Se vuelve a levantar con `docker compose up -d`.
- Borradas 5 imágenes de Docker de pruebas anteriores que ya no se usaban (~1,2 GB).

**Decisiones y porqué**
- No se borra el volumen todavía: borrarlo no tiene vuelta atrás y conviene poder hacer una demo con historial mientras el PR esté abierto. El profesor no lo necesita: al levantar el proyecto en su PC se crea su propia base de datos vacía.

**Pendiente**
- Revisión y merge del PR por parte del profesor.
- Después: `docker compose down -v`, borrar las imágenes `renfe_e2e-*` y quitar el worktree `EDEM_MDIA2627-renfe`.

## 2026-12-03 — PR abierto y carpeta renombrada a RENFE

**Hecho**
- Bloque 6 (simulacro de preguntas del profesor) hecho; las respuestas afinadas quedan en una chuleta privada fuera del repositorio, por decisión de Joaco.
- Joaco subió los commits y abrió el PR [a10pepo/EDEM_MDIA2627#442](https://github.com/a10pepo/EDEM_MDIA2627/pull/442).
- Carpeta renombrada de `RENFE_E2E` a `RENFE`. `docker-compose.yml` lleva ahora `name: renfe_e2e` para conservar los contenedores y el volumen con los datos (2,7 millones de posiciones desde el 12 de noviembre). Todo levantado de nuevo y 88 tests en verde.

**Problemas y solución**
- La validación automática del PR falló: "Esta Carpeta no es correcta, comprueba el nombre exacto de la carpeta: RENFE_E2E". El validador (`.github/code/pr_validation.py`) exige que la carpeta del alumno se llame como una del profesor en `PROFESORES/COMUN` o `PROFESORES/MDIA`; el ejercicio está en `PROFESORES/COMUN/RENFE`. Solución: renombrar a `RENFE`, como el resto de compañeros.
- Sin fijar el nombre del proyecto, Docker Compose lo toma de la carpeta y habría creado contenedores nuevos y una base de datos vacía. De ahí el `name: renfe_e2e`.
- Windows no dejó renombrar la carpeta (la tenía abierta VS Code): se movió su contenido a `RENFE` con `git mv` y la carpeta vieja quedó vacía; se borra al cerrar VS Code.

**Pendiente**
- Que la validación del PR pase y la revisión del profesor. Después, quitar el worktree `EDEM_MDIA2627-renfe`.

## 2026-12-03 — Bloque 5 (Docker y tests)

**Hecho**
- Bloque 5 de comprensión cerrado: Joaco explicó Docker como un entorno que se replica igual con los mismos ficheros, y los tests como comprobaciones de escenarios esperados y casos límite. Acertó por qué el colector espera a la base de datos y por qué los tests no dependen de la red. Conclusión añadida al README.

**Problemas y solución**
- Mezclaba el papel del `Dockerfile` (qué lleva una pieza) y del `docker-compose.yml` (cómo se levantan y conectan todas, incluidos los volúmenes): aclarado con una tabla.
- "Los tests validan el flujo completo": los nuestros son unitarios, pieza por pieza; no hay tests de integración. Queda dicho en el README.
- "El profesor tendría que dockerizar con una imagen de Python": ya está hecho; solo necesita Docker, el `.env` y `docker compose up --build`.

**Pendiente**
- Bloque 6 (cierre con preguntas del profesor). Push de los commits y PR al terminar.

## 2026-12-03 — Bloque 4 (nginx y la web)

**Hecho**
- Bloque 4 de comprensión cerrado: Joaco explicó nginx como el anfitrión que recibe y pasa el pedido al camarero (sin lógica de negocio) y que `app.js` se ejecuta en el navegador. Conclusión añadida al README.

**Decisiones y porqué**
- La web se describe como "la sala; técnicamente, el cliente de la API" porque Joaco preguntó si la web no era el cliente: en la analogía el cliente es la persona, en el modelo cliente-servidor el cliente es la web.

**Problemas y solución**
- "Si la API cae no se pinta nada": no es así. nginx sigue entregando la página; si ya estaba abierta quedan los últimos trenes atenuados con banda roja (comprobado en `app.js`), y si se abre con la API caída se ve el mapa sin trenes.
- "Se pregunta cada 5 s para validar la infraestructura": el motivo principal es que no se sabe en qué segundo publica Renfe; preguntando cada 5 s cada foto nueva se detecta como mucho 5 s tarde. Detectar antes una caída es un efecto secundario.

**Pendiente**
- Bloques 5 y 6 (Docker y tests, cierre). Push de los commits y PR al terminar.

## 2026-12-03 — Bloque 3 (la API)

**Hecho**
- Bloque 3 de comprensión cerrado: Joaco explicó la API como el camarero entre la web y la despensa y acertó las tres preguntas (404 si el tren no existe; 503 si cae la BD y recuperación sin reiniciar; una sola regla en `geo.py` para que colector y API no se contradigan). Conclusión añadida al README.

**Decisiones y porqué**
- Se recalca que a la API no solo le pregunta la web, también `curl` o Swagger: por eso tiene la carta documentada en `/docs`.

**Problemas y solución**
- En la analogía, la base de datos es la despensa y no la cocina (la cocina es el colector); aclarado.

**Pendiente**
- Bloques 4 a 6 (nginx y web, Docker y tests, cierre). Push de los commits y PR al terminar.

## 2026-12-03 — Bloque 2 (la base de datos)

**Hecho**
- Bloque 2 de comprensión cerrado: Joaco explicó la base de datos con sus palabras y acertó lo del volumen (los datos sobreviven salvo `down -v`) y que la API solo lee. Conclusión añadida al README en "Cómo funciona (en sencillo)".

**Decisiones y porqué**
- La conclusión deja claro que la web no habla con la base de datos sino con la API, y que la API podría escribir aunque no lo haga (usa el mismo usuario que el colector): son las dos confusiones que salieron al repasarlo.

**Problemas y solución**
- Confusión con los duplicados ("¿se guarda alguna fila?"): se aclaró con una línea de tiempo. La primera foto se guarda; la copia idéntica que llega después se descarta por la regla `UNIQUE` de la propia base de datos, no por `raw_payload`.

**Pendiente**
- Bloques 3 a 6 (API, nginx y web, Docker y tests, cierre). Push de los commits y PR al terminar.

## 2026-12-03 — Bloque 1 (el colector) y umbral de 4.000 m

**Hecho**
- Bloque 1 de comprensión cerrado: Joaco explicó el colector con sus palabras (pedir, limpiar, decidir, guardar) y acertó el test del umbral (999 m sí, 0,4 m no, 1.000 m exactos no). Conclusión añadida al README en "Cómo funciona (en sencillo)".
- Umbral por defecto cambiado de 1.000 a **4.000 m** en `.env.example`, `docker-compose.yml`, `renfe_collector.py` y `api/main.py`. Colector y API reconstruidos; la API ya devuelve `threshold_meters: 4000`. 88 tests en verde (usan su propio umbral de 1000 fijo, así que no dependen del valor por defecto).
- README: justificación del cambio, falsas alertas por falta de origen/destino/vía en el feed, y mejoras para reducirlas.

**Decisiones y porqué**
- 4.000 m: un AVE a 300 km/h necesita unos 3-4 km para frenar y recorre más de 1 km entre dos lecturas (15 s). Con 1.000 m la alerta llegaría tarde. Probado sobre una lectura real: 2 alertas con 1.000 m, 3 con 2.000 m, 7 con 4.000 m; no satura. Se vuelve al valor del enunciado cambiando solo el `.env`.
- Filtrar falsas alertas por sentido no se implementa: el feed solo trae `tripId`, `stopId` y `currentStatus`, sin origen, destino ni vía. Queda como mejora (ambos parados en estación, se acercan/se alejan, cruzar con el GTFS estático).

**Problemas y solución**
- Joaco necesitaba seguir en `main` con otro ejercicio y ver RENFE a la vez. Se creó un *worktree* `EDEM_MDIA2627-renfe` (junto a la carpeta del repo, fuera de él) con `rama-renfe-joaquin` y una copia del `.env`. Al terminar el PR se quita con `git worktree remove`.

**Pendiente**
- Bloques 2 a 6 (BD, API, nginx y web, Docker y tests, cierre).
- PR hacia `main` del profesor cuando estén todos los commits arriba; después, quitar el worktree.

## 2026-12-02 — Comprensión de la arquitectura (bloque 0) y README en sencillo

**Hecho**
- Rama `rama-renfe-joaquin` publicada en GitHub por Joaco (3 commits, de las fases 1-5 a la revisión).
- Empezado el repaso de la arquitectura en 7 bloques con la analogía del restaurante (Renfe proveedor, colector cocinero, BD despensa, API camarero, nginx portero, navegador sala). Bloque 0, "el viaje de un dato", cerrado.
- README: nueva sección **"Cómo funciona (en sencillo)"** al principio, con el esquema `docs/arquitectura.svg` y la conclusión del bloque 0 redactada a partir de la explicación de Joaco.

**Decisiones y porqué**
- Esquema como SVG con fondo blanco y colores fijos: GitHub lo muestra igual en modo claro y oscuro, y se puede editar como texto.
- Las conclusiones de cada bloque van al README a medida que se acuerdan: el README técnico no explicaba el proyecto a alguien que no programa.

**Problemas y solución**
- El `.env` desapareció de la carpeta. Causa: en `main` no existe el `.gitignore` de esta carpeta, así que Git veía el `.env` como fichero nuevo; al cambiar de rama, GitHub Desktop lo guardó en un *stash* junto con otros cambios de `main`. Solución: recuperar solo el `.env` del stash y añadir `.env`, `output/` y `__pycache__/` de esta carpeta a `.git/info/exclude` (lista de ignorados local, vale en todas las ramas y no se sube).
- El colector seguía con la versión anterior a la revisión: reconstruido con `docker compose up -d --build collector` y comprobado que guarda posiciones y alertas.

**Pendiente**
- Bloques 1 a 6 (colector por dentro, BD, API, nginx y web, Docker y tests, cierre con preguntas del profesor); añadir cada conclusión al README.
- Abrir el PR hacia `main` del repositorio del profesor.

## 2026-11-30 — Revisión senior y tests unitarios

**Hecho**
- Revisión completa del proyecto (colector, SQL, API, frontend, Docker) y corrección de lo importante:
  - **La API y el colector no aplicaban la misma regla:** el colector ignora pares a menos de 1 m, pero `/getDistancia` decía `would_alert: true`. Regla movida a `geo.py` (`mismo_punto`, `es_alerta`) y usada por los dos.
  - **Booleanos aceptados como coordenadas:** en Python `True` es un `int`, así que `latitude: true` pasaba la validación. Ahora se rechaza.
  - **"Últimos 30 minutos" no cubría 30 min:** hubo 717 alertas en 30 min y la página pide como mucho 500 (cubría ~20 min). Si se llega al máximo, el título dice "Anteriores · desde las HH:MM".
  - Con datos antiguos, el KPI de trenes marcaba 0 aunque el mapa mostraba los últimos trenes atenuados → ahora cuenta esos.
  - La API ya no corre como root (usuario `api` en su imagen).
  - `desde` sin zona horaria se documenta como UTC en Swagger.
- 88 tests unitarios (`tests/`): geo, colector y API, sin BD ni internet. Servicio `tests` en el compose con perfil `test` (no arranca con `docker compose up`).
- Comprobado que los tests detectan fallos: `<=` en el umbral y booleanos como coordenadas → 4 tests en rojo.
- **Arranque desde cero:** copia completa en otros puertos con la BD vacía → los 4 servicios arrancan solos, se crean las tablas y en segundos hay 157 trenes y 7 en alerta. Copia borrada después.
- README: sección de tests, desfase de 1 h documentado como hallazgo, crecimiento de la BD (1,1 GB en 18 días) y mejoras recomendadas.

**Decisiones y porqué**
- Tests de la API con una BD falsa en memoria: rápidos (< 2 s), sin depender de Docker ni de datos reales, y permiten probar el 503 en todos los endpoints.
- No se corrige a mano el desfase de 1 h: sería inventar la hora; lo que depende de "reciente" ya usa `received_at`.
- Retención de datos, usuario de solo lectura y SRI del CDN quedan como recomendaciones: o borran datos o cambian la BD existente, y no son necesarios para el enunciado.

**Problemas y solución**
- Joaco cambió a `main` para otro ejercicio y la carpeta `RENFE_E2E` desapareció del disco (no existe en `main`). No se perdió nada: el trabajo se hizo en un *worktree* aparte (`EDEM_MDIA2627-renfe`) sin tocar su checkout.
- El contador `mismo_punto` del colector chocaba con la nueva función `mismo_punto` → renombrado a `pares_mismo_punto`.

**Pendiente**
- **Joaco:** revisar el código para entenderlo (el enunciado pide comprender y documentar el código generado con IA). Mínimo: la animación (`web/app.js`), el proxy de nginx y la regla de alerta (`geo.py`).
- **Publicar la rama** `rama-renfe-joaquin` en GitHub y abrir el PR hacia `main` del repositorio del profesor.
- Los contenedores que están corriendo son la versión anterior a esta revisión: al volver a la rama, `docker compose up -d --build`.

## 2026-11-30 — Fase 6: frontend con movimiento animado

**Hecho**
- `web/`: `index.html`, `styles.css`, `app.js` (Leaflet 1.9.4 desde cdnjs, sin build) y `nginx.conf`; servicio `web` (nginx 1.27) en `localhost:8080`, espera a que la API esté *healthy*. Los 4 servicios arrancan con `docker compose up`.
- Trenes que se deslizan entre lecturas (interpolación una lectura por detrás), fundidos de entrada/salida, trenes en alerta rojos + más grandes + halo, líneas entre parejas, panel con KPIs, alertas actuales y de los últimos 30 min, ficha de tren al hacer clic, encuadre de la pareja al pulsar una alerta.
- Escritorio (panel lateral) y móvil (panel inferior desplegable) revisados con capturas.
- Comprobado: 76 de 140 trenes animándose a la vez durante los 16 s entre lecturas; API parada → banda roja y recuperación sola sin recargar.
- Quitada la línea `"GOLAZO"` que se había colado al principio de `mapa.py`.

**Decisiones y porqué**
- nginx como proxy de `/api`: un solo origen, sin CORS y el navegador nunca ve la BD.
- Canvas (`preferCanvas`) en vez de SVG: ~150 puntos redibujados 60 veces por segundo van fluidos.
- La duración de cada animación es el tiempo real entre lecturas (5–30 s), no un valor fijo.

**Problemas y solución**
- Con la API parada no salía la banda roja: nginx esperaba 60 s a conectar y el `fetch` nunca fallaba → `proxy_connect_timeout 3s` + `AbortSignal.timeout(8000)` en el `fetch`.
- nginx no arrancaba (bucle de reinicios) si la API estaba caída, porque resuelve `api` al iniciar → `resolver 127.0.0.11` + dirección en variable: se resuelve en cada petición y encuentra la API cuando vuelve.
- Encuadre inicial con zoom máximo si la pestaña carga sin tamaño (en segundo plano) → vista inicial fija y `fitBounds` cuando el contenedor ya mide algo.
- En móvil el panel tapaba media península → `fitBounds` con margen inferior igual a la altura del panel.
- Revisión de Joaco: los trenes iban "rebotando". Causa: sondeo cada 15 s desacompasado con el feed → la lectura nueva se detectaba con 0–15 s de retraso y el tren se paraba o cambiaba de ritmo. Solución: sondeo cada 5 s (la duración sigue siendo el tiempo real entre lecturas) y no repintar si la lectura no cambia. Medido: los trenes en marcha pasan el 94 % del tiempo moviéndose. El temblor de los trenes parados es ruido GPS real y se deja.

**Pendiente**
- Opcional (Fase 7): etiquetar alertas (paridad, misma estación), `flotaLD.json`, retención de datos, usuario de solo lectura para la API.
- Desactivar el mapa folium del colector si ya no se usa.

## 2026-11-30 — Fase 5: backend FastAPI

**Hecho**
- `api/main.py` (FastAPI + `psycopg_pool`) en su propio contenedor (`api/Dockerfile`), añadido al compose con `depends_on: db healthy` y *healthcheck* sobre `/health`.
- Endpoints: `/getAlertas` (límite 1–500, filtro `desde`, más recientes primero), `/getTren/{id}`, `/getDistancia/{id1}/{id2}`, más `/getPosiciones` y `/health` para el frontend. Modelos Pydantic en todas las respuestas; Swagger en `/docs`.
- Haversine movido a `geo.py`, compartido por colector y API (colector reconstruido, sigue igual).
- Probado contra la BD real (~2 M posiciones): 200 en todos los endpoints (~0,2 s), 404 tren inexistente, 409 tren con posición de hace 3 días, 422 mismo tren y `limit=0`, 503 con la BD parada y recuperación sola al arrancarla.

**Decisiones y porqué**
- "Reciente" se mide con `received_at` (reloj del colector), no con `position_timestamp`, por el desfase de 1 h del feed.
- Pool abierto con `wait=False`: la API arranca aunque la BD tarde y responde 503 mientras tanto, en vez de caerse.
- Errores de BD → 503 con mensaje claro, nunca 500 con traza.
- `alerting` en `/getPosiciones` = trenes en alertas de la última lectura guardada (mismo `received_at`).
- Contexto de build en la raíz para que la imagen de la API pueda copiar `geo.py`.

**Pendiente**
- Fase 6: frontend (`web/` con nginx + Leaflet, animación) según `especificacion.md`.

## 2026-11-30 — Recap y pendientes recuperados de la sesión del 12/11

**Hecho**
- Repaso del enunciado (`PROFESORES/RENFE/README.md`) frente al proyecto: fases 1-4 completas; faltan la 5 (FastAPI) y la 6 (frontend).
- Recuperadas del chat del 12/11 las ideas que se quedaron sin apuntar (abajo).
- Los contenedores `renfe_e2e-db-1` y `renfe_e2e-collector-1` llevan unas 2 semanas encendidos guardando datos.

**Ideas sin implementar (análisis del 12/11 con datos reales)**
- **Sentido por paridad del número de tren**: con 1 km, 7 de 9 alertas eran trenes en sentido contrario (probable cruce en vía doble). Ojo: en vía única el sentido contrario es justo el caso relevante, así que **etiquetar, no descartar**.
- **Trenes parados en estación**: si los dos están `STOPPED_AT` con el mismo `stop_id`, casi seguro andenes contiguos → etiqueta de probable falsa alarma.
- Propuesta: mantener la regla del enunciado (distancia < umbral) y añadir a cada alerta un campo `tipo` (cruce, estación, mismo sentido…) con color en el mapa/frontend.
- **Umbral por tipo de tren**: el feed GTFS no trae el tipo; inventarlo por los dígitos del número no es fiable → mejora futura.
- **Umbrales grandes no sirven**: 50 km daba 408 alertas con ~169 trenes (la distancia es en línea recta, no a lo largo de la vía).
- **API alternativa** `https://tiempo-real.largorecorrido.renfe.com/renfe-visor/flotaLD.json`: mismos 168 trenes, sin duplicados, hora por tren (`time`, coherente), tipo (`codProduct`), material (`mat`, confirma la doble composición), estación anterior/siguiente, origen/destino y retraso. Su hora cuadra con el reloj, lo que apunta a que el desfase de 1 h está en `header.timestamp` del GTFS.

**Especificación**: fases 5 y 6 definidas en [`especificacion.md`](especificacion.md) (arquitectura con nginx como proxy, frontend sin build con Leaflet, animación una lectura por detrás, estilo "centro de control nocturno").

**Pendiente**
- Fase 5: FastAPI en contenedor propio, Swagger en `/docs`, `/getAlertas` (límite y orden), `/getTren/{id}` (404), `/getDistancia/{id1}/{id2}` (validar que existan y sean recientes), modelos Pydantic.
- Fase 6: frontend en compose que consuma la API (posiciones, alertas, sondeo, estado sin datos).
  - **Deseable (pedido 30/11): movimiento animado.** Al refrescar cada X s, cada tren se desliza de su posición anterior a la nueva en vez de saltar. Implica: mapa Leaflet en el navegador que actualiza los marcadores sin recargar la página (el `meta refresh` de folium no sirve), interpolar lat/lon durante el intervalo de sondeo, trenes nuevos aparecen y los que desaparecen del feed se desvanecen. El trayecto es en línea recta (no seguimos la vía).
  - Para eso la API necesita además `GET /getPosiciones` (última posición de todos los trenes); el enunciado pide "como mínimo" los tres endpoints, así que se puede añadir.
- README final: ejemplo de alerta y limitaciones de los datos.
- Decidir si se usa `flotaLD.json` (aunque el enunciado pide el GTFS, permite documentar rutas alternativas) y cerrar el desfase de 1 h.
- Primer commit de `RENFE_E2E/` en `rama-renfe-joaquin` (sin `.env` ni `__pycache__`).

## 2026-11-12 — Fases 2, 3 y 4 (Docker, PostgreSQL, compose) + mapa de prueba

**Hecho**
- Colector reorganizado en funciones con bucle (`POLL_INTERVAL_SECONDS`, mínimo 15 s) y `RUN_ONCE` para pruebas.
- `db.py` + `sql/init.sql`: tablas `train_positions` y `train_alerts`, índices y deduplicación con `UNIQUE` + `ON CONFLICT DO NOTHING`.
- `Dockerfile` (python:3.12-slim) y `docker-compose.yml` (PostgreSQL 16 con volumen y healthcheck; el colector espera a `service_healthy`).
- `mapa.py`: mapa folium en `output/mapa.html`, estilo oscuro tipo panel, se recarga cada 15 s.
- Credenciales en `.env` (ignorado por git); `.env.example` como plantilla.
- Comprobado: `docker compose up` arranca solo, guarda posiciones y alertas, y el mapa se ve bien en escritorio y móvil.

**Decisiones y porqué**
- Mapa rápido con folium en vez del frontend completo: el enunciado no permite que el navegador lea SQL y el backend es la Fase 5.
- Alertas con el id menor siempre en "a", para que A-B y B-A sean la misma fila.
- Todo en `TIMESTAMPTZ` / UTC.
- `db.py` solo se importa si hay `DB_HOST`: el colector sigue funcionando en local sin base de datos.
- Carpeta `sql/` (no `db/`) para no confundirla con el módulo `db.py`.

**Problemas y solución**
- Los tiles CartoDB dark_matter ahora piden API key (marca "API KEY REQUIRED") → cambio a Esri World Dark Gray.
- El zoom tapaba el panel → zoom arriba a la derecha. En móvil la escala pisaba el panel → panel más arriba.

**Pendiente**
- Desfase de 1 h entre `header.timestamp` y la recepción (visible en el panel del mapa).
- Fase 5: FastAPI (`/getAlertas`, `/getTren/{id}`, `/getDistancia/{id1}/{id2}`).
- Fase 6: frontend conectado a la API.

## 2026-11-12 — Fase 1: consumo de API y alertas en Python

**Hecho**
- Inspección del feed JSON de Renfe (GTFS Realtime) y mapeo de campos (ver README).
- `renfe_collector.py`: descarga, validación, deduplicación, Haversine, comparación de pares y alertas.
- Umbral configurable con `ALERT_DISTANCE_METERS`; modo sin conexión con `RENFE_SAMPLE_FILE`.
- Ejemplo anonimizado en `sample/vehicle_positions_sample.json` con casos de prueba.

**Decisiones y porqué**
- Imprescindibles: `vehicle_id`, latitud y longitud (sin ellos no hay distancia ni a quién alertar). El resto, opcional.
- `current_status` es opcional: no hace falta para calcular distancias.
- `route_id` = `NULL`: no viene en el feed.
- Horas en UTC: `position_timestamp` sale del `header` (una sola por lectura) y `received_at` del reloj del colector.
- Pares con `j = i + 1`: cada par se compara una sola vez y nunca un tren consigo mismo.
- Deduplicación por `vehicle_id` (se queda la primera aparición): el feed repite trenes con distinto `tripId` y la misma posición.
- Pares a menos de 1 m se ignoran: se asumen como el mismo tren físico (doble composición, cambio de número).

**Problemas y solución**
- `KeyError: 'stopId'`: algunos trenes no lo traen → uso de `.get()` y validación por campos.
- Alertas falsas a 0 m: eran trenes duplicados en el feed → deduplicación + filtro de mismo punto.
- VS Code añadía imports no deseados (`anyio`, `regex`) → desactivar *Auto Import Completions* de Pylance.

**Pendiente**
- Investigar el desfase de ~1 h entre `header.timestamp` y la hora de recepción.
- ~~Bucle, mapa y Dockerfile~~ → hechos (ver entrada superior).
