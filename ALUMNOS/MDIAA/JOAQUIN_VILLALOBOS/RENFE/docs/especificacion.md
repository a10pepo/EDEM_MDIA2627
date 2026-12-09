# Especificación — Fases 5 (API) y 6 (frontend)

> Estado de partida (30/11): colector + PostgreSQL funcionando ~18 días → ~2 M posiciones, 1.027 trenes distintos, ~68 k alertas.
> Este documento fija **qué** se construye y **por qué**, antes de escribir código.

## 1. Arquitectura objetivo

```
navegador ──► web (nginx :8080) ──/api/*──► api (FastAPI :8000) ──► db (PostgreSQL)
                    │                                                  ▲
                    └─ HTML/CSS/JS estáticos                collector ─┘
```

| Servicio | Imagen | Puerto en tu PC | Nuevo |
|---|---|---|---|
| `db` | postgres:16-alpine | 127.0.0.1:5434 | — |
| `collector` | `Dockerfile` | — | — |
| `api` | `api/Dockerfile` (python:3.12-slim + uvicorn) | 127.0.0.1:8000 (`/docs`) | ✅ |
| `web` | nginx:alpine + `web/` | 127.0.0.1:8080 | ✅ |

**Decisiones**
- **nginx hace de proxy de `/api` → `api:8000`.** El navegador solo habla con un origen: sin CORS, sin credenciales en el cliente y sin acceso directo a SQL (lo exige el enunciado).
- **Frontend sin build** (HTML + JS + Leaflet desde CDN con versión fija). Para un panel de una pantalla, React/Vite añade un paso de compilación y dependencias sin aportar nada; así el código es corto y se puede explicar línea a línea (el enunciado pide entenderlo y documentarlo).
- **Haversine en un único módulo `geo.py`** que usan colector y API (misma fórmula, un solo sitio que testear). El contexto de build de `api` es la raíz del proyecto para poder copiarlo.
- El mapa folium (`output/mapa.html`) se mantiene hasta que el frontend esté terminado; después se desactiva (`MAP_OUTPUT` vacío) y se documenta como prototipo.

## 2. API (Fase 5)

Configuración por entorno: `DB_*` (como el colector), `FRESHNESS_SECONDS` (por defecto `120`): una posición es **reciente** si `received_at` tiene menos de esa antigüedad.

Pool de conexiones `psycopg_pool`, solo consultas de lectura. Todas las horas salen en **ISO 8601 UTC**; el frontend las pasa a hora de Madrid.

| Endpoint | Respuesta | Errores |
|---|---|---|
| `GET /getAlertas?limit=50&desde=<iso>` | Lista de alertas, más recientes primero: trenes A/B, coordenadas, `distance_meters`, `threshold_meters`, `received_at`. `limit` 1–500. | 422 parámetros inválidos |
| `GET /getTren/{id}` | Última posición del tren + `trip_id`, `stop_id`, `current_status`, `received_at`, `is_recent` | 404 si no existe |
| `GET /getDistancia/{id1}/{id2}` | `distance_meters`, `threshold_meters`, `would_alert` (distancia < umbral), las dos posiciones y sus horas | 404 si alguno no existe · 409 si alguna posición no es reciente · 422 si `id1 == id2` |
| `GET /getPosiciones` *(extra, para el mapa)* | Última posición de cada tren reciente + `alerting: bool` si está en una alerta de la última lectura | — |
| `GET /health` *(extra)* | `{db: ok, last_received_at}` | 503 si la BD no responde |

- Errores de BD → **503** con mensaje claro, nunca un 500 con traza.
- Respuestas validadas con modelos Pydantic (aparecen documentadas en Swagger).
- "Última posición de cada tren": `SELECT DISTINCT ON (vehicle_id) … WHERE received_at > now() - FRESHNESS ORDER BY vehicle_id, received_at DESC` (aprovecha `idx_positions_received`).

## 3. Frontend (Fase 6)

### Comportamiento
- Sondeo de `/api/getPosiciones` y `/api/getAlertas` cada **5 s**. *(Cambiado el 30/11: con 15 s el retraso al detectar cada lectura variaba entre 0 y 15 s y los trenes iban a tirones.)*
- **Movimiento animado:** cada marcador se interpola linealmente de su posición anterior a la nueva durante todo el intervalo, con `requestAnimationFrame`. Se pinta **una lectura por detrás** de la última recibida: así el tren está siempre en movimiento y nunca se queda quieto esperando datos (técnica habitual en mapas de flotas). Trayecto en línea recta, no por la vía.
- Trenes nuevos aparecen con fundido; los que dejan de venir en el feed se desvanecen.
- Si la pestaña está oculta, la animación se pausa y al volver se salta directamente a la posición actual.
- Clic en un tren → ficha con `/api/getTren/{id}`. Clic en una alerta → encuadra los dos trenes y dibuja la línea discontinua entre ellos con la distancia.

### Estados (obligatorios por el enunciado)
| Estado | Qué se ve |
|---|---|
| Cargando | Esqueleto del panel + "Conectando…" |
| API caída | Banda roja arriba: "Servicio no disponible, reintentando" (se reintenta solo) |
| Sin datos recientes | Banda ámbar: "Última lectura hace X min"; los trenes se muestran atenuados |
| Sin alertas | "Sin alertas en la última lectura" en gris, no un hueco vacío |

### Estilo visual — "centro de control nocturno"
Continúa el del mapa prototipo, que ya funcionaba bien en escritorio y móvil.

| Token | Valor | Uso |
|---|---|---|
| fondo | `#0d1117` | página y panel |
| superficie | `#161b22` | tarjetas, KPIs |
| borde | `#30363d` | separadores |
| texto / secundario | `#e6edf3` / `#8b949e` | |
| tren | `#22d3ee` (cian) | marcadores normales, KPIs |
| alerta | `#ff3b5c` (rojo) | trenes en alerta, distancias |
| aviso | `#f5a524` (ámbar) | datos antiguos; futuras etiquetas de alerta |

- Mapa base Esri World Dark Gray (sin API key).
- Tipografía del sistema (`system-ui`); cifras con `tabular-nums` para que no bailen al cambiar.
- Un tren en alerta no se distingue **solo** por color: además es más grande y lleva un halo pulsante (accesible para daltónicos).
- **Escritorio:** mapa a pantalla completa + panel lateral derecho de 360 px (KPIs: trenes, alertas, umbral, última lectura; lista de alertas; leyenda; aviso legal).
- **Móvil (< 768 px):** mapa completo + panel inferior desplegable con los KPIs siempre visibles y la lista al deslizar.
- Pie fijo: *"Datos operativos orientativos. No es un sistema de seguridad ferroviaria."*

## 4. Fuera de alcance (posible Fase 7)
- Etiquetar alertas (cruce por paridad, misma estación) y umbral por tipo de tren.
- Cambiar o complementar el feed con `flotaLD.json`.
- Política de retención (hoy ~110 k filas/día; asumible para el ejercicio).
- Usuario de BD de solo lectura para la API.

## 5. Criterios de "terminado"
1. `docker compose up` levanta los 4 servicios sin pasos manuales.
2. `http://localhost:8000/docs` muestra los endpoints y se pueden probar; 404/409/422/503 responden como se indica.
3. `http://localhost:8080` muestra los trenes moviéndose suavemente y las alertas actualizándose.
4. Parar `api` → aparece la banda de "no disponible"; al arrancarla, se recupera sola.
5. Capturas revisadas en escritorio y en móvil.
6. README con ejemplo de alerta (JSON real de `/getAlertas`) y limitaciones de los datos; entrada en la bitácora.
