"""Bus data. Open to everyone, within the request limit."""
from datetime import datetime, timedelta
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from psycopg.rows import dict_row

from .. import summary
from . import models
from .access import Database, public

router = APIRouter(prefix="/api/v1", tags=["buses"], dependencies=[Depends(public)])
WEEK = "(SELECT DISTINCT service_date FROM mart.route_day ORDER BY service_date DESC LIMIT 7)"
RANKING = """SELECT position, route_id, short_name AS name, long_name AS between, trips, stops,
                    early_pct::float, on_time_pct::float, late_pct::float, average_delay_s FROM mart.route_ranking"""
ORDER = {"late": "late_pct DESC", "on_time": "on_time_pct DESC", "early": "early_pct DESC",
         "average": "average_delay_s DESC"}


def rows(conn, query, values=()):
    return conn.cursor(row_factory=dict_row).execute(query, values).fetchall()


@router.get("/summary", response_model=models.Summary)
def get_summary(request: Request, conn: Database):
    """Totals of the last 7 days with data."""
    def build():
        return rows(conn, f"""
            SELECT (SELECT max(position_at) FROM core.vehicle) AS updated_at,
                   min(service_date) AS first_day, max(service_date) AS last_day,
                   coalesce(sum(trips), 0) AS trips, coalesce(sum(stops), 0) AS stops,
                   round(100.0 * sum(early) / sum(stops), 1)::float AS early_pct,
                   round(100.0 * sum(on_time) / sum(stops), 1)::float AS on_time_pct,
                   round(100.0 * sum(late) / sum(stops), 1)::float AS late_pct,
                   ARRAY(SELECT slot FROM mart.collected_slot
                         WHERE day = (now() AT TIME ZONE 'Europe/Dublin')::date ORDER BY slot) AS slots_today
            FROM mart.route_day WHERE service_date IN {WEEK}""")[0]
    return request.app.state.store.cached("summary", 60, build)


@router.get("/routes", response_model=list[models.Route])
def get_routes(request: Request, conn: Database, sort: Literal["late", "on_time", "early", "average"] = "late"):
    """Ranking of the last 7 days with data. Routes with fewer than 20 trips are left out."""
    return request.app.state.store.cached(
        f"routes:{sort}", 300, lambda: rows(conn, f"{RANKING} ORDER BY {ORDER[sort]}, position, name, route_id"))


@router.get("/search", response_model=list[models.RouteName])
def search(conn: Database, q: Annotated[str, Query(min_length=1, max_length=60)]):
    """Bus routes by number or place, best matches first."""
    text = q.strip().lower()
    return rows(conn, """
        SELECT route_id, short_name AS name, long_name AS between FROM ref.route
        WHERE route_type = %(bus)s AND (starts_with(lower(short_name), %(q)s) OR strpos(lower(long_name), %(q)s) > 0)
        ORDER BY lower(short_name) = %(q)s DESC, starts_with(lower(short_name), %(q)s) DESC,
                 route_id IN (SELECT route_id FROM mart.route_day) DESC, length(short_name), short_name, route_id
        LIMIT 10""", {"q": text, "bus": summary.BUS}) if text else []


@router.get("/routes/{route_id}", response_model=models.RouteDetail)
def get_route(request: Request, conn: Database, route_id: str):
    """Where along the route, and at what time, the delay appears."""
    def build():
        found = rows(conn, "SELECT route_id, short_name AS name, long_name AS between FROM ref.route "
                           "WHERE route_id = %s AND route_type = %s", (route_id, summary.BUS))
        if not found:
            return None
        ranking = rows(conn, f"{RANKING} WHERE route_id = %s", (route_id,))
        # The longest trip seen in each direction stands for the route.
        trips = rows(conn, f"""
            SELECT DISTINCT ON (direction_id) direction_id, trip_id, headsign FROM (
                SELECT coalesce(t.direction_id, 0) AS direction_id, trip_id, t.headsign, count(*) AS size
                FROM ref.trip t JOIN ref.stop_time USING (trip_id)
                WHERE t.route_id = %s
                  AND EXISTS (SELECT FROM core.trip seen WHERE seen.trip_id = t.trip_id AND seen.service_date IN {WEEK})
                GROUP BY trip_id) sizes
            ORDER BY direction_id, size DESC, trip_id""", (route_id,))
        directions = [{"direction_id": trip["direction_id"], "towards": trip["headsign"], "stops": rows(conn, f"""
            SELECT s.stop_id, coalesce(name.name, s.stop_id) AS name, coalesce(d.stops, 0) AS buses, d.average_delay_s
            FROM ref.stop_time s LEFT JOIN ref.stop name USING (stop_id)
            LEFT JOIN (SELECT stop_id, sum(stops) AS stops,
                              round(sum(delay_sum_s)::numeric / sum(stops))::int AS average_delay_s
                       FROM mart.stop_day WHERE route_id = %s AND service_date IN {WEEK} GROUP BY stop_id) d
                USING (stop_id)
            WHERE s.trip_id = %s ORDER BY s.stop_sequence""", (route_id, trip["trip_id"]))} for trip in trips]
        hours = rows(conn, f"""
            SELECT hour, sum(stops) AS stops, round(100.0 * sum(late) / sum(stops), 1)::float AS late_pct
            FROM mart.route_hour WHERE route_id = %s AND service_date IN {WEEK} GROUP BY hour ORDER BY hour""", (route_id,))
        return {**found[0], "ranking": ranking[0] if ranking else None, "directions": directions, "hours": hours}
    detail = request.app.state.store.cached(f"route:{route_id}", 300, build)
    if detail is None:
        raise HTTPException(404, "Route not found")
    return detail


@router.get("/vehicles", response_model=models.Vehicles)
def get_vehicles(request: Request, conn: Database):
    """Buses seen in the last 10 minutes, with the delay at the last stop they passed."""
    def build():
        found = rows(conn, """
            SELECT v.latitude, v.longitude, v.trip_id, r.route_id, r.short_name AS route, t.headsign AS towards
            FROM core.vehicle v LEFT JOIN ref.trip t USING (trip_id)
            LEFT JOIN ref.route r ON r.route_id = coalesce(t.route_id, v.route_id)
            WHERE v.position_at > now() - interval '10 minutes'""")
        today = datetime.now(ZoneInfo("Europe/Dublin")).date()
        trips = [bus["trip_id"] for bus in found if bus["trip_id"]]
        # After midnight, yesterday's last buses are still running.
        delays = summary.current_delays(conn, [today - timedelta(days=1), today], trips) if trips else {}
        updated = conn.execute("SELECT max(position_at) FROM core.vehicle").fetchone()[0]
        return {"updated_at": updated, "vehicles": [{**bus, "delay_s": delays.get(bus["trip_id"])} for bus in found]}
    return request.app.state.store.cached("vehicles", 30, build)


@router.get("/lines", response_model=list[models.Line])
def get_lines(request: Request, response: Response, conn: Database):
    """The path of every bus route, for drawing the map."""
    response.headers["Cache-Control"] = "public, max-age=3600"
    return request.app.state.store.cached(
        "lines", 3600, lambda: rows(conn, "SELECT route_id, points FROM ref.route_line ORDER BY route_id, direction_id"))


@router.get("/quality", response_model=list[models.Check])
def get_quality(request: Request, conn: Database):
    """Checks made on each of the last 7 days."""
    return request.app.state.store.cached("quality", 300, lambda: rows(conn, """
        SELECT service_date, name, value, passed FROM mart.quality
        WHERE service_date > (SELECT max(service_date) FROM mart.quality) - 7 ORDER BY service_date DESC, name"""))
