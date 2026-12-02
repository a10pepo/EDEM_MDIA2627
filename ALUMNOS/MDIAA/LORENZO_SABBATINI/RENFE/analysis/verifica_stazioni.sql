-- =============================================================================
-- verifica_stazioni.sql
-- DOMANDA: prev_station / next_station (codEstAnt / codEstSig) sono TUTTE le
-- stazioni da cui il treno passa, o solo quelle dove si FERMA?
--
-- METODO: per ogni tratto "prev -> next" che abbiamo salvato, cerchiamo lo
-- stesso servizio nell'orario ufficiale Renfe (GTFS, schema "gtfs") e contiamo
-- quante FERMATE ci sono tra le due stazioni.
--   fermate_in_mezzo = 0  -> sono fermate consecutive dell'orario
-- Il GTFS contiene SOLO fermate commerciali: se è sempre 0, il feed salta
-- le stazioni dove il treno passa senza fermarsi.
-- =============================================================================
WITH tratti AS (                 -- ogni tratto distinto visto dal collector
    SELECT DISTINCT trip_id, prev_station, next_station
    FROM train_positions
    WHERE prev_station <> next_station          -- escludiamo i treni fermi
),
confronto AS (
    SELECT t.trip_id, t.prev_station, t.next_station,
           -- quante fermate dell'orario stanno tra prev e next
           MIN(sn.stop_sequence - sp.stop_sequence - 1) AS fermate_in_mezzo
    FROM tratti t
    LEFT JOIN gtfs.trips g      ON g.trip_short_name = lpad(t.trip_id, 5, '0')
    LEFT JOIN gtfs.stop_times sp ON sp.trip_id = g.trip_id AND sp.stop_id = t.prev_station
    LEFT JOIN gtfs.stop_times sn ON sn.trip_id = g.trip_id AND sn.stop_id = t.next_station
    GROUP BY t.trip_id, t.prev_station, t.next_station
)
SELECT CASE
         WHEN fermate_in_mezzo IS NULL THEN 'non trovato nel GTFS'
         WHEN fermate_in_mezzo = 0     THEN 'fermate CONSECUTIVE'
         ELSE 'salta ' || fermate_in_mezzo || ' fermate'
       END AS risultato,
       count(*) AS tratti
FROM confronto
GROUP BY 1
ORDER BY 2 DESC;

-- PROVA CONCRETA: i tratti più lunghi in linea d'aria (km, formula di Haversine)
SELECT DISTINCT p.trip_id,
       a.stop_name AS stazione_precedente,
       b.stop_name AS stazione_successiva,
       round((2 * 6371 * asin(sqrt(
           power(sin(radians(b.stop_lat - a.stop_lat) / 2), 2) +
           cos(radians(a.stop_lat)) * cos(radians(b.stop_lat)) *
           power(sin(radians(b.stop_lon - a.stop_lon) / 2), 2))))::numeric) AS km
FROM train_positions p
JOIN gtfs.stops a ON a.stop_id = p.prev_station
JOIN gtfs.stops b ON b.stop_id = p.next_station
WHERE p.prev_station <> p.next_station
ORDER BY km DESC
LIMIT 10;
