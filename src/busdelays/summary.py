"""Turns one service day of reports into the numbers the site will show."""
EARLY, LATE = -60, 300  # on time: from 1 minute early to 5 minutes late
SUSPICIOUS = (-1800, 7200)  # outside of this the value is counted as bad data
BUS = 3  # GTFS route_type
FIRST_HOUR = 6  # collection is checked from 06:00 to midnight

# One row per stop the bus has already passed, with its delay. `trips` limits it to some trips.
PASSED = """
WITH origin AS (  -- GTFS counts from noon minus 12 hours, which differs from midnight when clocks change
    SELECT ((%(day)s::date + time '12:00') AT TIME ZONE 'Europe/Dublin') - interval '12 hours' AS at
), planned AS (
    SELECT t.trip_id, t.last_seen, coalesce(r.route_id, t.route_id) AS route_id, s.stop_sequence, s.stop_id,
           origin.at + make_interval(secs => s.arrival_s) AS arrival_at,
           origin.at + make_interval(secs => s.departure_s) AS departure_at
    FROM core.trip t
    CROSS JOIN origin
    JOIN ref.stop_time s USING (trip_id)
    LEFT JOIN ref.trip r USING (trip_id)
    JOIN ref.route route ON route.route_id = coalesce(r.route_id, t.route_id) AND route.route_type = %(bus)s
    WHERE t.service_date = %(day)s AND t.status <> 'CANCELED'
      AND (%(trips)s::text[] IS NULL OR t.trip_id = ANY(%(trips)s))
), report AS (
    SELECT p.*, d.status, d.last_reported,
           coalesce(d.arrival_delay, extract(epoch FROM d.arrival_at - p.arrival_at)::int) AS arriving,
           coalesce(d.departure_delay, extract(epoch FROM d.departure_at - p.departure_at)::int) AS leaving
    FROM planned p
    LEFT JOIN core.stop_delay d
        ON (d.service_date, d.trip_id, d.stop_sequence) = (%(day)s, p.trip_id, p.stop_sequence)
), checked AS (  -- a report that left the feed counts only if the bus had passed the stop by then
    SELECT *, coalesce(status = 'SKIPPED' AND last_reported IS NULL, false) AS skipped,
           coalesce(
               status = 'NO_DATA' AND last_reported IS NULL
               OR status NOT IN ('SKIPPED', 'NO_DATA') AND coalesce(arriving, leaving) IS NOT NULL
                  AND (last_reported IS NULL
                       OR arrival_at + make_interval(secs => coalesce(arriving, leaving)) <= last_reported),
               false) AS reported
    FROM report
), grouped AS (
    SELECT *, count(*) FILTER (WHERE reported) OVER (PARTITION BY trip_id ORDER BY stop_sequence) AS block
    FROM checked
), filled AS (  -- stops between two reports inherit the delay of the previous one
    SELECT *,
           CASE WHEN reported AND status <> 'NO_DATA' THEN coalesce(arriving, leaving)
                ELSE max(CASE WHEN reported AND status <> 'NO_DATA' THEN coalesce(leaving, arriving) END)
                     OVER (PARTITION BY trip_id, block) END AS delay_s,
           max(CASE WHEN reported AND status <> 'NO_DATA'
                    THEN greatest(abs(coalesce(arriving, 0)), abs(coalesce(leaving, 0))) END)
               OVER (PARTITION BY trip_id) AS largest
    FROM grouped
)
SELECT trip_id, route_id, stop_sequence, stop_id, delay_s,
       extract(hour FROM arrival_at AT TIME ZONE 'Europe/Dublin')::smallint AS hour,
       largest = 0 AS untracked,  -- zero at every stop means no tracking, not a perfect trip
       delay_s NOT BETWEEN %(lowest)s AND %(highest)s AS suspicious
FROM filled
WHERE NOT skipped AND delay_s IS NOT NULL AND arrival_at + make_interval(secs => delay_s) <= last_seen
"""
EVENTS = "CREATE TEMP TABLE event ON COMMIT DROP AS " + PASSED

COUNTS = """count(*), count(*) FILTER (WHERE delay_s < %(early)s),
            count(*) FILTER (WHERE delay_s BETWEEN %(early)s AND %(late)s),
            count(*) FILTER (WHERE delay_s > %(late)s), sum(delay_s)"""
SUMMARIES = {
    "route_day": "route_id, count(DISTINCT trip_id)",
    "route_hour": "route_id, hour",
    "stop_day": "stop_id, route_id",
}

# name: (query, minimum, maximum, critical)
CHECKS = {
    "collected_time": ("""
        SELECT count(DISTINCT floor(extract(epoch FROM feed_at) / 600)) / ((24 - %(first_hour)s) * 6.0)
        FROM raw.poll WHERE ok AND feed = 'TripUpdates'
          AND feed_at >= (%(day)s::date + make_interval(hours => %(first_hour)s)) AT TIME ZONE 'Europe/Dublin'
          AND feed_at < (%(day)s::date + 1)::timestamp AT TIME ZONE 'Europe/Dublin'""", 0.9, None, False),
    "failed_requests": ("""
        SELECT avg((NOT ok)::int) FROM raw.poll
        WHERE (polled_at AT TIME ZONE 'Europe/Dublin')::date = %(day)s""", None, 0.05, False),
    "trips_without_timetable": ("""
        SELECT avg((NOT EXISTS (SELECT FROM ref.stop_time s WHERE s.trip_id = t.trip_id))::int)
        FROM core.trip t WHERE service_date = %(day)s""", None, 0.05, True),
    "stops_without_name": ("""
        SELECT avg((s.stop_id IS NULL)::int) FROM event e LEFT JOIN ref.stop s USING (stop_id)""", None, 0.01, True),
    "suspicious_delays": ("SELECT avg(suspicious::int) FROM event", None, 0.01, False),
    "untracked_trips": ("""
        SELECT count(DISTINCT trip_id) FILTER (WHERE untracked)::float / nullif(count(DISTINCT trip_id), 0)
        FROM event""", None, 0.1, False),
}


def limits(day, trips=None):
    return {"day": day, "trips": trips, "bus": BUS, "lowest": SUSPICIOUS[0], "highest": SUSPICIOUS[1]}


def current_delays(conn, days, trips):
    """{trip_id: seconds} at the last stop each trip has passed."""
    delays = {}
    for day in days:
        delays.update(conn.execute(
            f"""SELECT DISTINCT ON (trip_id) trip_id, delay_s FROM ({PASSED}) passed
                WHERE NOT untracked AND NOT suspicious ORDER BY trip_id, stop_sequence DESC""",
            limits(day, trips)).fetchall())
    return delays


def build_day(conn, day):
    """Rebuild every number of one day. Running it again gives the same result."""
    values = {**limits(day), "early": EARLY, "late": LATE, "first_hour": FIRST_HOUR}
    results = {}
    with conn.transaction():
        conn.execute(EVENTS, values)
        for table, keys in SUMMARIES.items():
            conn.execute(f"DELETE FROM mart.{table} WHERE service_date = %s", (day,))
            group = ", ".join(key for key in keys.split(", ") if "(" not in key)
            conn.execute(
                f"""INSERT INTO mart.{table} SELECT %(day)s, {keys}, {COUNTS} FROM event
                    WHERE NOT untracked AND NOT suspicious GROUP BY {group}""", values)
        for name, (query, minimum, maximum, critical) in CHECKS.items():
            value = float(conn.execute(query, values).fetchone()[0] or 0)
            passed = (minimum is None or value >= minimum) and (maximum is None or value <= maximum)
            results[name] = (value, passed, critical)
            conn.execute(
                """INSERT INTO mart.quality (service_date, name, value, minimum, maximum, critical, passed)
                   VALUES (%s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (service_date, name) DO UPDATE SET value = excluded.value, minimum = excluded.minimum,
                       maximum = excluded.maximum, critical = excluded.critical, passed = excluded.passed,
                       checked_at = now()""", (day, name, value, minimum, maximum, critical, passed))
    return results


def problems(conn, day):
    """Checks that failed on a day, critical ones first."""
    return conn.execute(
        "SELECT name, value, critical FROM mart.quality WHERE service_date = %s AND NOT passed "
        "ORDER BY critical DESC, name", (day,)).fetchall()
