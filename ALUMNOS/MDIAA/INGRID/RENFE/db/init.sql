-- =============================================================================
-- FASE 3 - Esquema de la base de datos
-- PostgreSQL ejecuta este fichero automaticamente la PRIMERA vez que arranca
-- (cuando el volumen de datos esta vacio).
-- Todas las horas se guardan como TIMESTAMPTZ (instante exacto, en UTC).
-- =============================================================================

-- -----------------------------------------------------------------------------
-- Posiciones de los trenes (propuesta del enunciado + campos de nuestro modelo)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS train_positions (
    id                 BIGSERIAL PRIMARY KEY,
    vehicle_id         TEXT NOT NULL,              -- numero de tren comercial
    trip_id            TEXT,
    route_id           TEXT,                       -- Renfe no lo envia: NULL
    latitude           DOUBLE PRECISION NOT NULL CHECK (latitude  BETWEEN -90  AND 90),
    longitude          DOUBLE PRECISION NOT NULL CHECK (longitude BETWEEN -180 AND 180),
    current_status     TEXT,                       -- STOPPED_AT / IN_TRANSIT_TO
    stop_id            TEXT,                       -- parada actual o siguiente
    heading_deg        REAL CHECK (heading_deg >= 0 AND heading_deg < 360),
    position_timestamp TIMESTAMPTZ,                -- hora del feed (cabecera)
    received_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),  -- hora de lectura
    raw_payload        JSONB,                      -- entidad original del JSON

    -- Deduplicacion: un tren solo puede tener UNA posicion por hora del feed.
    CONSTRAINT uq_position_vehicle_time UNIQUE (vehicle_id, position_timestamp)
);

-- La restriccion UNIQUE ya crea un indice (vehicle_id, position_timestamp):
-- sirve para "ultima posicion del tren X". Este otro sirve para
-- "posiciones recientes de todos los trenes".
CREATE INDEX IF NOT EXISTS idx_positions_time
    ON train_positions (position_timestamp DESC);


-- -----------------------------------------------------------------------------
-- Alertas de proximidad (diseno propio)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS proximity_alerts (
    id                  BIGSERIAL PRIMARY KEY,
    -- Los dos trenes (Python los guarda ordenados: vehicle_id_1 < vehicle_id_2)
    vehicle_id_1        TEXT NOT NULL,
    vehicle_id_2        TEXT NOT NULL,
    trip_id_1           TEXT,
    trip_id_2           TEXT,
    latitude_1          DOUBLE PRECISION NOT NULL,
    longitude_1         DOUBLE PRECISION NOT NULL,
    latitude_2          DOUBLE PRECISION NOT NULL,
    longitude_2         DOUBLE PRECISION NOT NULL,
    distance_meters     DOUBLE PRECISION NOT NULL CHECK (distance_meters >= 0),
    threshold_meters    DOUBLE PRECISION NOT NULL CHECK (threshold_meters > 0),
    -- Contexto de nuestras hipotesis
    status_1            TEXT,
    status_2            TEXT,
    heading_1           REAL,
    heading_2           REAL,
    consecutive_numbers BOOLEAN NOT NULL DEFAULT FALSE,
    direction_source    TEXT CHECK (direction_source IN ('rumbo', 'parada_y_paridad')),
    category            TEXT NOT NULL CHECK (category IN (
                            'misma_posicion', 'en_estacion', 'sentidos_opuestos',
                            'posible_alcance', 'sentido_desconocido')),
    -- Horas
    position_timestamp  TIMESTAMPTZ,              -- hora del feed (cabecera)
    captured_at         TIMESTAMPTZ NOT NULL,     -- hora en que la detectamos

    -- Las reglas del enunciado, garantizadas tambien por la base de datos
    CONSTRAINT ck_alert_two_trains    CHECK (vehicle_id_1 <> vehicle_id_2),
    CONSTRAINT ck_alert_below_threshold CHECK (distance_meters < threshold_meters),
    -- Deduplicacion: una alerta por pareja y por lectura del feed
    CONSTRAINT uq_alert_pair_time UNIQUE (vehicle_id_1, vehicle_id_2, position_timestamp)
);

-- "Alertas mas recientes" (lo que pedira GET /getAlertas)
CREATE INDEX IF NOT EXISTS idx_alerts_captured
    ON proximity_alerts (captured_at DESC);

-- "Alertas recientes de una categoria" (p. ej. solo posible_alcance)
CREATE INDEX IF NOT EXISTS idx_alerts_category_captured
    ON proximity_alerts (category, captured_at DESC);