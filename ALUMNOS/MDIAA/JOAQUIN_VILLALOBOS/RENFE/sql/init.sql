-- Se ejecuta automaticamente la PRIMERA vez que arranca el contenedor de PostgreSQL
-- (cuando el volumen de datos esta vacio).

-- Posiciones de los trenes: una fila por tren y por "pantallazo" de Renfe
CREATE TABLE IF NOT EXISTS train_positions (
    id                 BIGSERIAL PRIMARY KEY,
    vehicle_id         TEXT NOT NULL,                  -- numero de tren (vehicle.vehicle.id)
    trip_id            TEXT,                           -- puede no venir
    route_id           TEXT,                           -- no viene en el feed actual -> NULL
    stop_id            TEXT,
    current_status     TEXT,
    latitude           DOUBLE PRECISION NOT NULL CHECK (latitude  BETWEEN -90  AND 90),
    longitude          DOUBLE PRECISION NOT NULL CHECK (longitude BETWEEN -180 AND 180),
    position_timestamp TIMESTAMPTZ,                    -- hora del header de Renfe (UTC)
    received_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),  -- hora del colector (UTC)
    raw_payload        JSONB,                          -- el tren tal cual vino, por si hace falta revisarlo
    -- Deduplicacion: si Renfe no ha actualizado y leemos el mismo pantallazo dos veces,
    -- la segunda vez no se inserta nada (ON CONFLICT DO NOTHING en el colector)
    CONSTRAINT uq_position UNIQUE (vehicle_id, position_timestamp)
);

-- Posicion mas reciente de un tren: WHERE vehicle_id = ? ORDER BY received_at DESC LIMIT 1
CREATE INDEX IF NOT EXISTS idx_positions_vehicle_time ON train_positions (vehicle_id, received_at DESC);
-- Posiciones recientes de todos los trenes (mapa / frontend)
CREATE INDEX IF NOT EXISTS idx_positions_received ON train_positions (received_at DESC);


-- Alertas de proximidad: una fila por pareja de trenes y por pantallazo
CREATE TABLE IF NOT EXISTS train_alerts (
    id                 BIGSERIAL PRIMARY KEY,
    vehicle_id_a       TEXT NOT NULL,
    trip_id_a          TEXT,
    latitude_a         DOUBLE PRECISION NOT NULL,
    longitude_a        DOUBLE PRECISION NOT NULL,
    vehicle_id_b       TEXT NOT NULL,
    trip_id_b          TEXT,
    latitude_b         DOUBLE PRECISION NOT NULL,
    longitude_b        DOUBLE PRECISION NOT NULL,
    distance_meters    DOUBLE PRECISION NOT NULL CHECK (distance_meters >= 0),
    threshold_meters   DOUBLE PRECISION NOT NULL,      -- umbral vigente cuando se genero la alerta
    position_timestamp TIMESTAMPTZ,
    received_at        TIMESTAMPTZ NOT NULL,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    -- El colector guarda siempre el id menor en "a": asi A-B y B-A son la misma pareja
    CONSTRAINT chk_pair_order CHECK (vehicle_id_a < vehicle_id_b),
    CONSTRAINT uq_alert UNIQUE (vehicle_id_a, vehicle_id_b, position_timestamp)
);

-- Alertas por fecha (de mas reciente a mas antigua)
CREATE INDEX IF NOT EXISTS idx_alerts_received ON train_alerts (received_at DESC);
