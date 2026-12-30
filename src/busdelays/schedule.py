"""Downloads the GTFS timetable and loads routes, stops, trips and planned times."""
import csv
import io
import sys
import zipfile
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

import psycopg
import requests

from . import config, store

TABLES = {
    "route": ("routes.txt", {"route_id": "route_id", "agency_id": "agency_id",
                             "short_name": "route_short_name", "long_name": "route_long_name", "route_type": "route_type"}),
    "stop": ("stops.txt", {"stop_id": "stop_id", "code": "stop_code", "name": "stop_name",
                           "latitude": "stop_lat", "longitude": "stop_lon"}),
    "trip": ("trips.txt", {"trip_id": "trip_id", "route_id": "route_id",
                           "headsign": "trip_headsign", "direction_id": "direction_id"}),
}


def load_schedule(conn, zip_path):
    counts = {}
    with zipfile.ZipFile(zip_path) as archive, conn.transaction():
        for table, (file_name, columns) in TABLES.items():
            names = list(columns)
            conn.execute(f"CREATE TEMP TABLE new_{table} (LIKE ref.{table}) ON COMMIT DROP")
            total = 0
            with archive.open(file_name) as raw, conn.cursor().copy(
                f"COPY new_{table} ({', '.join(names)}) FROM STDIN"
            ) as copy:
                for row in csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig", newline="")):
                    copy.write_row([row.get(source) or None for source in columns.values()])
                    total += 1
            if not total:
                raise ValueError(f"{file_name} is empty")
            key, rest = names[0], names[1:]
            changes = ", ".join(f"{name} = excluded.{name}" for name in rest)
            conn.execute(
                f"INSERT INTO ref.{table} ({', '.join(names)}) SELECT {', '.join(names)} FROM new_{table} "
                f"ON CONFLICT ({key}) DO UPDATE SET {changes}"
            )
            counts[table] = total
        if "shapes.txt" in archive.namelist():
            counts["line"] = _load_lines(conn, archive)
    return counts


def simplify(points, tolerance):
    """Douglas-Peucker: drop points that barely change the shape of a line."""
    keep, pending = {0, len(points) - 1}, [(0, len(points) - 1)]
    while pending:
        first, last = pending.pop()
        (x1, y1), (x2, y2) = points[first], points[last]
        length = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
        largest, index = tolerance, None
        for i in range(first + 1, last):
            x, y = points[i]
            gap = (abs((x2 - x1) * (y1 - y) - (x1 - x) * (y2 - y1)) / length if length
                   else ((x - x1) ** 2 + (y - y1) ** 2) ** 0.5)
            if gap > largest:
                largest, index = gap, i
        if index is not None:
            keep.add(index)
            pending += [(first, index), (index, last)]
    return [points[i] for i in sorted(keep)]


def _rows(archive, name):
    return csv.DictReader(io.TextIOWrapper(archive.open(name), encoding="utf-8-sig", newline=""))


def _load_lines(conn, archive):
    """The most used path of each bus route in each direction, for the map."""
    buses = {row["route_id"] for row in _rows(archive, "routes.txt") if row["route_type"] == "3"}
    used = defaultdict(Counter)
    for trip in _rows(archive, "trips.txt"):
        if trip["route_id"] in buses and trip.get("shape_id"):
            used[trip["route_id"], int(trip["direction_id"] or 0)][trip["shape_id"]] += 1
    chosen = {key: shapes.most_common(1)[0][0] for key, shapes in used.items()}
    wanted, points = set(chosen.values()), defaultdict(list)
    for row in _rows(archive, "shapes.txt"):
        if row["shape_id"] in wanted:
            points[row["shape_id"]].append(
                (int(row["shape_pt_sequence"]), float(row["shape_pt_lon"]), float(row["shape_pt_lat"])))
    conn.execute("DELETE FROM ref.route_line")
    total = 0
    for (route_id, direction_id), shape_id in chosen.items():
        # A degree of longitude in Ireland is about 0.6 of a degree of latitude.
        line = simplify([(lon * 0.6, lat) for _, lon, lat in sorted(points[shape_id])], 0.0004) if points[shape_id] else []
        if len(line) < 2:
            continue
        flat = [round(value * 10_000) for x, y in line for value in (x / 0.6, y)]
        conn.execute("INSERT INTO ref.route_line VALUES (%s, %s, %s)", (route_id, direction_id, flat))
        total += 1
    return total


def scheduled_trips(zip_path, days):
    """Bus trips planned for any of the given days."""
    days = {day.strftime("%Y%m%d"): f"{day:%A}".lower() for day in days}
    with zipfile.ZipFile(zip_path) as archive:
        running = {(row["service_id"], day) for row in _rows(archive, "calendar.txt") for day, weekday in days.items()
                   if row[weekday] == "1" and row["start_date"] <= day <= row["end_date"]}
        for row in _rows(archive, "calendar_dates.txt"):
            if row["date"] in days:
                (running.add if row["exception_type"] == "1" else running.discard)((row["service_id"], row["date"]))
        services = {service for service, _ in running}
        buses = {row["route_id"] for row in _rows(archive, "routes.txt") if row["route_type"] == "3"}
        return {row["trip_id"] for row in _rows(archive, "trips.txt")
                if row["service_id"] in services and row["route_id"] in buses}


def _seconds(text):
    """'25:10:00' means 01:10 on the next day, still in the same service day."""
    hours, minutes, seconds = map(int, text.split(":"))
    return hours * 3600 + minutes * 60 + seconds


def load_stop_times(conn, zip_path, day, planned=()):
    """Store the times of the trips seen on `day`, and of the `planned` ones, if new. Returns how many trips."""
    wanted = {row[0] for row in conn.execute(
        """SELECT trip_id FROM (SELECT trip_id FROM core.trip WHERE service_date = %s
                                UNION SELECT unnest(%s::text[])) asked
           WHERE NOT EXISTS (SELECT FROM ref.stop_time known WHERE known.trip_id = asked.trip_id)""",
        (day, list(planned)))}
    if not wanted:
        return 0
    found = set()
    with zipfile.ZipFile(zip_path) as archive, archive.open("stop_times.txt") as raw, conn.transaction():
        rows = csv.reader(io.TextIOWrapper(raw, encoding="utf-8-sig", newline=""))
        header = next(rows)
        trip, sequence, stop, arrival, departure = map(
            header.index, ("trip_id", "stop_sequence", "stop_id", "arrival_time", "departure_time"))
        with conn.cursor().copy(
            "COPY ref.stop_time (trip_id, stop_sequence, stop_id, arrival_s, departure_s) FROM STDIN"
        ) as copy:
            for row in rows:
                if row[trip] in wanted and row[arrival] and row[departure]:
                    copy.write_row((row[trip], int(row[sequence]), row[stop],
                                    _seconds(row[arrival]), _seconds(row[departure])))
                    found.add(row[trip])
    return len(found)


def download(url, path, get=requests.get):
    """Fetch the timetable if it changed. The old file stays until the new one is complete."""
    path = Path(path)
    tag_file, part = path.with_suffix(".etag"), path.with_suffix(".part")
    headers = {"If-None-Match": tag_file.read_text()} if path.exists() and tag_file.exists() else {}
    with get(url, headers=headers, stream=True, timeout=(10, 60)) as response:
        if response.status_code == 304:
            return False
        response.raise_for_status()
        with part.open("wb") as file:
            for chunk in response.iter_content(1 << 20):
                file.write(chunk)
        tag = response.headers.get("ETag", "")
    with zipfile.ZipFile(part) as archive:  # raises if the download was cut
        archive.getinfo("stop_times.txt")
    part.replace(path)
    tag_file.write_text(tag)
    return True


def main():
    with psycopg.connect(config.database_url(), autocommit=True) as conn:
        store.create_schema(conn)
        print(load_schedule(conn, sys.argv[1]))
        today = date.today()
        print("Trips with new times:", load_stop_times(conn, sys.argv[1], today, scheduled_trips(sys.argv[1], [today])))


if __name__ == "__main__":
    main()
