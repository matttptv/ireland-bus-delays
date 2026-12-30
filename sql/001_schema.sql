CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS core;
CREATE SCHEMA IF NOT EXISTS ref;

-- One row per request, successful or not, so gaps in the history are visible.
CREATE TABLE IF NOT EXISTS raw.poll (
    poll_id     bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    feed        text        NOT NULL CHECK (feed IN ('TripUpdates', 'Vehicles')),
    polled_at   timestamptz NOT NULL,
    feed_at     timestamptz,
    ok          boolean     NOT NULL,
    http_status int,
    error       text,
    entities    int,
    skipped     int,
    body_gz     bytea
);
CREATE INDEX IF NOT EXISTS poll_polled_at ON raw.poll (polled_at);

CREATE TABLE IF NOT EXISTS core.trip (
    service_date date        NOT NULL,
    trip_id      text        NOT NULL,
    route_id     text,
    direction_id smallint,
    start_time   text,
    status       text        NOT NULL,
    first_seen   timestamptz NOT NULL,
    last_seen    timestamptz NOT NULL,
    PRIMARY KEY (service_date, trip_id)
);

-- The latest delay reported for each stop of each trip. Partitioned by service day.
-- The NTA lists only the stops where the delay changes: the ones in between inherit it.
-- last_reported is NULL while the stop is in the feed. When it disappears, it keeps the
-- time of the last feed that had it, so an abandoned forecast is not taken as a fact.
CREATE TABLE IF NOT EXISTS core.stop_delay (
    service_date    date        NOT NULL,
    trip_id         text        NOT NULL,
    stop_sequence   int         NOT NULL,
    stop_id         text        NOT NULL,
    status          text        NOT NULL,
    arrival_delay   int,
    departure_delay int,
    arrival_at      timestamptz,
    departure_at    timestamptz,
    updated_at      timestamptz NOT NULL,
    last_reported   timestamptz,
    PRIMARY KEY (service_date, trip_id, stop_sequence)
) PARTITION BY RANGE (service_date);

-- Only the last known position of each vehicle, for the live map.
CREATE TABLE IF NOT EXISTS core.vehicle (
    vehicle_id  text PRIMARY KEY,
    trip_id     text,
    route_id    text,
    latitude    double precision NOT NULL,
    longitude   double precision NOT NULL,
    bearing     real,
    position_at timestamptz NOT NULL
);

CREATE TABLE IF NOT EXISTS ref.route (
    route_id text PRIMARY KEY, agency_id text, short_name text, long_name text,
    route_type int NOT NULL
);
CREATE TABLE IF NOT EXISTS ref.stop (
    stop_id text PRIMARY KEY, code text, name text NOT NULL,
    latitude double precision, longitude double precision
);
-- Old trips are kept: past delays still point to them after a new timetable.
CREATE TABLE IF NOT EXISTS ref.trip (
    trip_id text PRIMARY KEY, route_id text NOT NULL, headsign text, direction_id smallint
);
-- Planned times in seconds after the start of the service day. Only for trips we have seen.
CREATE TABLE IF NOT EXISTS ref.stop_time (
    trip_id text NOT NULL, stop_sequence int NOT NULL, stop_id text NOT NULL,
    arrival_s int NOT NULL, departure_s int NOT NULL,
    PRIMARY KEY (trip_id, stop_sequence)
);
