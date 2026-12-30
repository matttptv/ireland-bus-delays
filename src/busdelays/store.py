"""Everything that writes to PostgreSQL. Each save is one transaction."""
import gzip
from dataclasses import astuple
from datetime import timedelta
from pathlib import Path

from psycopg import sql

SQL_FOLDER = Path(__file__).parents[2] / "sql"


def create_schema(conn, folder=SQL_FOLDER):
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(730147)")  # collector and Airflow may start together
        for path in sorted(folder.glob("*.sql")):
            conn.execute(path.read_text(encoding="utf-8"))


def _save_poll(conn, feed, polled_at, parsed, body):
    conn.execute(
        """INSERT INTO raw.poll (feed, polled_at, feed_at, ok, http_status, entities, skipped, body_gz)
           VALUES (%s, %s, %s, true, 200, %s, %s, %s)""",
        (feed, polled_at, parsed.feed_at, parsed.entities, parsed.skipped, gzip.compress(body, 6)),
    )


def save_failure(conn, feed, polled_at, error, status=None):
    with conn.transaction():
        conn.execute(
            "INSERT INTO raw.poll (feed, polled_at, ok, http_status, error) VALUES (%s, %s, false, %s, %s)",
            (feed, polled_at, status, error),
        )


def _copy_to_temp(conn, table, columns, rows):
    """Load rows into a temporary table, much faster than one INSERT per row."""
    name, target = sql.Identifier(f"new_{table}"), sql.Identifier("core", table)
    fields = sql.SQL(", ").join(map(sql.Identifier, columns))
    conn.execute(
        sql.SQL("CREATE TEMP TABLE {} ON COMMIT DROP AS SELECT {} FROM {} WITH NO DATA").format(name, fields, target)
    )
    with conn.cursor().copy(sql.SQL("COPY {} ({}) FROM STDIN").format(name, fields)) as copy:
        for row in rows:
            copy.write_row(astuple(row))


def _create_partition(conn, day):
    conn.execute(
        sql.SQL("CREATE TABLE IF NOT EXISTS {} PARTITION OF core.stop_delay FOR VALUES FROM ({}) TO ({})").format(
            sql.Identifier("core", f"stop_delay_{day:%Y%m%d}"),
            sql.Literal(day.isoformat()), sql.Literal((day + timedelta(days=1)).isoformat()),
        )
    )


def save_trip_updates(conn, polled_at, parsed, body):
    with conn.transaction():
        _save_poll(conn, "TripUpdates", polled_at, parsed, body)
        for day in sorted({stop.service_date for stop in parsed.stops}):
            _create_partition(conn, day)
        _copy_to_temp(conn, "trip",
                      ("service_date", "trip_id", "route_id", "direction_id", "start_time", "status"), parsed.trips)
        _copy_to_temp(conn, "stop_delay",
                      ("service_date", "trip_id", "stop_sequence", "stop_id", "status",
                       "arrival_delay", "departure_delay", "arrival_at", "departure_at"), parsed.stops)
        conn.execute("ANALYZE new_trip")
        conn.execute("ANALYZE new_stop_delay")
        # Ignore trips already known from a feed as recent as this one.
        for table in ("new_stop_delay", "new_trip"):
            conn.execute(
                f"""DELETE FROM {table} new USING core.trip old
                    WHERE (old.service_date, old.trip_id) = (new.service_date, new.trip_id)
                      AND old.last_seen >= %s""",
                (parsed.feed_at,),
            )
        # core.trip still holds the previous feed time: the last one that had the missing stops.
        conn.execute(
            """UPDATE core.stop_delay old SET last_reported = trip.last_seen
               FROM core.trip trip JOIN new_trip USING (service_date, trip_id)
               WHERE (old.service_date, old.trip_id) = (trip.service_date, trip.trip_id)
                 AND old.last_reported IS NULL
                 AND NOT EXISTS (SELECT FROM new_stop_delay new
                                 WHERE (new.service_date, new.trip_id, new.stop_sequence)
                                     = (old.service_date, old.trip_id, old.stop_sequence))"""
        )
        # A stop sent without any value keeps the last known one.
        conn.execute(
            """INSERT INTO core.stop_delay AS old
                   (service_date, trip_id, stop_sequence, stop_id, status,
                    arrival_delay, departure_delay, arrival_at, departure_at, updated_at)
               SELECT service_date, trip_id, stop_sequence, new.stop_id, new.status,
                      v.arrival_delay, v.departure_delay, v.arrival_at, v.departure_at, %s
               FROM new_stop_delay new
               LEFT JOIN core.stop_delay known USING (service_date, trip_id, stop_sequence)
               CROSS JOIN LATERAL (
                   SELECT new.arrival_delay, new.departure_delay, new.arrival_at, new.departure_at
                   WHERE num_nonnulls(new.arrival_delay, new.departure_delay, new.arrival_at, new.departure_at) > 0
                   UNION ALL
                   SELECT known.arrival_delay, known.departure_delay, known.arrival_at, known.departure_at
                   WHERE num_nonnulls(new.arrival_delay, new.departure_delay, new.arrival_at, new.departure_at) = 0
               ) v
               ON CONFLICT (service_date, trip_id, stop_sequence) DO UPDATE SET
                   stop_id = excluded.stop_id, status = excluded.status,
                   arrival_delay = excluded.arrival_delay, departure_delay = excluded.departure_delay,
                   arrival_at = excluded.arrival_at, departure_at = excluded.departure_at,
                   updated_at = excluded.updated_at, last_reported = NULL
               WHERE old.last_reported IS NOT NULL
                  OR (old.stop_id, old.status, old.arrival_delay, old.departure_delay, old.arrival_at, old.departure_at)
                     IS DISTINCT FROM (excluded.stop_id, excluded.status, excluded.arrival_delay,
                                       excluded.departure_delay, excluded.arrival_at, excluded.departure_at)""",
            (parsed.feed_at,),
        )
        conn.execute(
            """INSERT INTO core.trip AS old
               SELECT new.*, %(feed_at)s, %(feed_at)s FROM new_trip new
               ON CONFLICT (service_date, trip_id) DO UPDATE SET
                   route_id = coalesce(excluded.route_id, old.route_id),
                   direction_id = coalesce(excluded.direction_id, old.direction_id),
                   start_time = coalesce(excluded.start_time, old.start_time),
                   status = excluded.status, last_seen = excluded.last_seen""",
            {"feed_at": parsed.feed_at},
        )


def save_vehicles(conn, polled_at, parsed, body):
    with conn.transaction():
        _save_poll(conn, "Vehicles", polled_at, parsed, body)
        _copy_to_temp(conn, "vehicle",
                      ("vehicle_id", "trip_id", "route_id", "latitude", "longitude", "bearing", "position_at"),
                      parsed.vehicles)
        conn.execute(
            """INSERT INTO core.vehicle AS old SELECT * FROM new_vehicle
               ON CONFLICT (vehicle_id) DO UPDATE SET
                   trip_id = excluded.trip_id, route_id = excluded.route_id,
                   latitude = excluded.latitude, longitude = excluded.longitude,
                   bearing = excluded.bearing, position_at = excluded.position_at
               WHERE old.position_at < excluded.position_at"""
        )


def last_poll(conn):
    """(feed, polled_at) of the latest request, or None."""
    return conn.execute("SELECT feed, polled_at FROM raw.poll ORDER BY polled_at DESC LIMIT 1").fetchone()


def purge_raw(conn, before):
    """Drop old response bodies but keep the log of requests."""
    with conn.transaction():
        return conn.execute(
            "UPDATE raw.poll SET body_gz = NULL WHERE polled_at < %s AND body_gz IS NOT NULL", (before,)
        ).rowcount


def main():
    import psycopg

    from . import config
    with psycopg.connect(config.database_url(), autocommit=True) as conn:
        create_schema(conn)


if __name__ == "__main__":
    main()
