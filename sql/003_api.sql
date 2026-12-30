CREATE TABLE IF NOT EXISTS ref.route_line (
    route_id text NOT NULL, direction_id smallint NOT NULL,
    points int[] NOT NULL,  -- longitude, latitude, longitude... in ten-thousandths of a degree
    PRIMARY KEY (route_id, direction_id)
);
CREATE INDEX IF NOT EXISTS trip_route ON ref.trip (route_id);

-- Ten-minute slots with data, counted from midnight in Dublin.
CREATE OR REPLACE VIEW mart.collected_slot AS
SELECT DISTINCT (feed_at AT TIME ZONE 'Europe/Dublin')::date AS day,
       floor(extract(epoch FROM (feed_at AT TIME ZONE 'Europe/Dublin')::time) / 600)::int AS slot
FROM raw.poll WHERE ok AND feed = 'TripUpdates';

CREATE SCHEMA IF NOT EXISTS app;
CREATE TABLE IF NOT EXISTS app.account (
    account_id    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email         text NOT NULL UNIQUE,
    password_hash text NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now()
);
-- Tokens and keys are stored only as hashes, so a leaked table does not open any account.
CREATE TABLE IF NOT EXISTS app.session (
    token_hash bytea PRIMARY KEY,
    account_id bigint NOT NULL REFERENCES app.account ON DELETE CASCADE,
    expires_at timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS session_account ON app.session (account_id);
CREATE TABLE IF NOT EXISTS app.api_key (
    key_id     bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    account_id bigint NOT NULL REFERENCES app.account ON DELETE CASCADE,
    name       text NOT NULL,
    hint       text NOT NULL,
    key_hash   bytea NOT NULL UNIQUE,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS api_key_account ON app.api_key (account_id);
CREATE TABLE IF NOT EXISTS app.favourite (
    account_id bigint NOT NULL REFERENCES app.account ON DELETE CASCADE,
    route_id   text NOT NULL REFERENCES ref.route,
    PRIMARY KEY (account_id, route_id)
);

-- The API reads bus data and writes only to accounts. It cannot see the raw responses.
DO $$
BEGIN
    IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'bus_api') THEN
        GRANT USAGE ON SCHEMA core, ref, mart, app TO bus_api;
        GRANT SELECT ON ALL TABLES IN SCHEMA core, ref, mart TO bus_api;
        GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA app TO bus_api;
    END IF;
END $$;
