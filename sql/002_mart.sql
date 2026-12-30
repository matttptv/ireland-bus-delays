CREATE SCHEMA IF NOT EXISTS mart;

-- Sums, not averages, so that several days can be added together.
CREATE TABLE IF NOT EXISTS mart.route_day (
    service_date date NOT NULL, route_id text NOT NULL,
    trips int NOT NULL, stops int NOT NULL,
    early int NOT NULL, on_time int NOT NULL, late int NOT NULL, delay_sum_s bigint NOT NULL,
    PRIMARY KEY (service_date, route_id)
);
CREATE TABLE IF NOT EXISTS mart.route_hour (
    service_date date NOT NULL, route_id text NOT NULL, hour smallint NOT NULL,
    stops int NOT NULL, early int NOT NULL, on_time int NOT NULL, late int NOT NULL, delay_sum_s bigint NOT NULL,
    PRIMARY KEY (service_date, route_id, hour)
);
CREATE TABLE IF NOT EXISTS mart.stop_day (
    service_date date NOT NULL, stop_id text NOT NULL, route_id text NOT NULL,
    stops int NOT NULL, early int NOT NULL, on_time int NOT NULL, late int NOT NULL, delay_sum_s bigint NOT NULL,
    PRIMARY KEY (service_date, stop_id, route_id)
);
CREATE TABLE IF NOT EXISTS mart.quality (
    service_date date NOT NULL, name text NOT NULL, value double precision NOT NULL,
    minimum double precision, maximum double precision, critical boolean NOT NULL, passed boolean NOT NULL,
    checked_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (service_date, name)
);

-- Last 7 days with data. Routes with fewer than 20 trips are left out.
CREATE OR REPLACE VIEW mart.route_ranking AS
SELECT rank() OVER (ORDER BY sum(d.late)::numeric / sum(d.stops) DESC) AS position,
       r.route_id, r.short_name, r.long_name,
       sum(d.trips) AS trips, sum(d.stops) AS stops,
       round(100.0 * sum(d.late) / sum(d.stops), 1) AS late_pct,
       round(100.0 * sum(d.early) / sum(d.stops), 1) AS early_pct,
       round(sum(d.delay_sum_s) / 60.0 / sum(d.stops), 1) AS average_delay_min,
       round(100.0 * sum(d.on_time) / sum(d.stops), 1) AS on_time_pct,
       round(sum(d.delay_sum_s)::numeric / sum(d.stops))::int AS average_delay_s
FROM mart.route_day d JOIN ref.route r USING (route_id)
WHERE d.service_date IN (SELECT DISTINCT service_date FROM mart.route_day ORDER BY service_date DESC LIMIT 7)
GROUP BY r.route_id
HAVING sum(d.trips) >= 20;
