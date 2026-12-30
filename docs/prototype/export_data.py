"""Saves real data for the prototype. Usage: python export_data.py gtfs.zip YYYY-MM-DD"""
import csv
import io
import json
import sys
import zipfile
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

import psycopg

from busdelays import config, summary

DAY, MIN_TRIPS = date.fromisoformat(sys.argv[2]), 10


def simplify(points, tolerance):
    """Douglas-Peucker without recursion."""
    keep, pending = {0, len(points) - 1}, [(0, len(points) - 1)]
    while pending:
        a, b = pending.pop()
        (x1, y1), (x2, y2) = points[a], points[b]
        length = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
        best, index = tolerance, None
        for i in range(a + 1, b):
            x, y = points[i]
            gap = (abs((x2 - x1) * (y1 - y) - (x1 - x) * (y2 - y1)) / length if length
                   else ((x - x1) ** 2 + (y - y1) ** 2) ** 0.5)
            if gap > best:
                best, index = gap, i
        if index is not None:
            keep.add(index)
            pending += [(a, index), (index, b)]
    return [points[i] for i in sorted(keep)]


with psycopg.connect(config.database_url(), autocommit=True) as conn:
    summary.build_day(conn, DAY)
    rows = lambda query, *values: conn.execute(query, values).fetchall()
    with conn.transaction():
        conn.execute(summary.EVENTS.replace("SELECT trip_id, route_id, stop_id,", "SELECT trip_id, route_id, stop_id, stop_sequence,"),
                     {"day": DAY, "bus": summary.BUS, "lowest": summary.SUSPICIOUS[0], "highest": summary.SUSPICIOUS[1]})
        now = dict(rows("""SELECT DISTINCT ON (trip_id) trip_id, delay_s FROM event
                           WHERE NOT untracked AND NOT suspicious ORDER BY trip_id, stop_sequence DESC"""))
    updated = rows("SELECT to_char(max(position_at) AT TIME ZONE 'Europe/Dublin', 'HH24:MI') FROM core.vehicle")[0][0]
    buses = [[round(la, 4), round(lo, 4), now.get(trip), name, sign] for la, lo, trip, name, sign in rows(
        """SELECT v.latitude, v.longitude, v.trip_id, r.short_name, t.headsign FROM core.vehicle v
           LEFT JOIN ref.trip t USING (trip_id) LEFT JOIN ref.route r ON r.route_id = t.route_id
           WHERE v.position_at > (SELECT max(position_at) FROM core.vehicle) - interval '10 minutes'""")]
    ranked = rows("""SELECT r.route_id, r.short_name, r.long_name, d.trips, d.stops, d.early, d.on_time, d.late, d.delay_sum_s
                     FROM mart.route_day d JOIN ref.route r USING (route_id) WHERE service_date = %s AND trips >= %s
                     ORDER BY d.late::float / d.stops DESC""", DAY, MIN_TRIPS)
    routes = []
    for rid, name, long_name, trips, stops, early, on_time, late, total in ranked:
        sample = rows("""SELECT s.trip_id, t.headsign FROM core.trip c JOIN ref.trip t USING (trip_id) JOIN ref.stop_time s USING (trip_id)
                         WHERE c.service_date = %s AND t.route_id = %s GROUP BY 1, 2, t.direction_id
                         ORDER BY count(*) DESC, 1 LIMIT 1""", DAY, rid)[0]
        path = [[n, seen, round(delay) if seen else None] for n, seen, delay in rows(
            """SELECT st.name, coalesce(d.stops, 0), d.delay_sum_s::float / d.stops FROM ref.stop_time s JOIN ref.stop st USING (stop_id)
               LEFT JOIN mart.stop_day d ON (d.service_date, d.stop_id, d.route_id) = (%s, s.stop_id, %s)
               WHERE s.trip_id = %s ORDER BY s.stop_sequence""", DAY, rid, sample[0])]
        hours = {h: [n, l, round(t / n)] for h, n, l, t in rows(
            "SELECT hour, stops, late, delay_sum_s FROM mart.route_hour WHERE service_date = %s AND route_id = %s", DAY, rid)}
        routes.append(dict(id=rid, name=name, long=long_name, sign=sample[1], trips=trips, stops=stops, early=early,
                           on=on_time, late=late, avg=round(total / stops), path=path, hours=hours))
    totals = rows("SELECT sum(trips), sum(stops), sum(early), sum(on_time), sum(late) FROM mart.route_day WHERE service_date = %s", DAY)[0]
    slots = [int(s) for (s,) in rows("""SELECT DISTINCT floor(extract(epoch FROM (feed_at AT TIME ZONE 'Europe/Dublin') - %s::timestamp) / 600)
                                        FROM raw.poll WHERE ok AND feed = 'TripUpdates' ORDER BY 1""", DAY)]
    bus_routes = {r for (r,) in rows("SELECT route_id FROM ref.route WHERE route_type = 3")}

archive = zipfile.ZipFile(sys.argv[1])
read = lambda name: csv.DictReader(io.TextIOWrapper(archive.open(name), encoding="utf-8-sig"))
common = defaultdict(Counter)
for trip in read("trips.txt"):
    if trip["route_id"] in bus_routes:
        common[trip["route_id"], trip["direction_id"]][trip["shape_id"]] += 1
owner = {counts.most_common(1)[0][0]: key[0] for key, counts in common.items()}
points = defaultdict(list)
for point in read("shapes.txt"):
    if point["shape_id"] in owner:
        points[point["shape_id"]].append((float(point["shape_pt_lon"]) * 0.6, float(point["shape_pt_lat"])))
lines = []
for shape, line in points.items():
    flat, last = [], (0, 0)
    for x, y in simplify(line, 0.0004):
        current = (round(x / 0.6 * 1e4), round(y * 1e4))
        flat += [current[0] - last[0], current[1] - last[1]]  # differences are shorter to write
        last = current
    lines.append([owner[shape], flat])
data = dict(day=DAY.isoformat(), updated=updated, buses=buses, routes=routes, totals=[int(t) for t in totals], slots=slots, lines=lines)
target = Path(__file__).with_name("data.js")
target.write_text("window.DATA=" + json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
print(target.stat().st_size // 1024, "KB", len(buses), "buses", sum(b[2] is not None for b in buses), "with delay", len(routes), "routes", len(lines), "lines", totals, slots)
print([(r["name"], r["sign"], r["trips"], round(100 * r["late"] / r["stops"])) for r in routes[:6]])
