"""Trip T1 is planned to stop at 12:00, 12:10, 12:20, 12:30 and 12:40 in Dublin."""
from datetime import UTC, date, datetime, timedelta

import pytest

from busdelays import store
from busdelays.parse import parse_trip_updates
from busdelays.summary import build_day, problems
from conftest import feed, stop, trip

DAY = date(2026, 12, 30)


def at(hour, minute=0):
    return int(datetime(2026, 12, 30, hour, minute, tzinfo=UTC).timestamp())


def report(conn, moment, *stops, **fields):
    body = feed(trip(stops=stops, **fields), at=moment)
    store.save_trip_updates(conn, datetime.fromtimestamp(moment, UTC), parse_trip_updates(body), body)


def plan(conn, trip_id="T1", route_id="R1", start=12 * 3600):
    conn.execute("INSERT INTO ref.trip VALUES (%s, %s, 'Town', 0) ON CONFLICT DO NOTHING", (trip_id, route_id))
    for number in range(1, 6):
        seconds = start + (number - 1) * 600
        conn.execute("INSERT INTO ref.stop_time VALUES (%s, %s, %s, %s, %s)",
                     (trip_id, number, f"S{number}", seconds, seconds))
        conn.execute("INSERT INTO ref.stop VALUES (%s, NULL, 'Stop', 53, -6) ON CONFLICT DO NOTHING", (f"S{number}",))


@pytest.fixture
def ready(conn):
    conn.execute("INSERT INTO ref.route VALUES ('R1', 'A', '46A', 'Town', 3), ('L1', 'B', 'Red', 'Tram', 0)")
    plan(conn)
    return conn


def day_row(conn):
    return conn.execute("SELECT trips, stops, early, on_time, late, delay_sum_s FROM mart.route_day").fetchall()


def test_stops_between_reports_inherit_the_delay(ready):
    report(ready, at(14), stop(1, 60), stop(3, 600))
    build_day(ready, DAY)
    assert day_row(ready) == [(1, 5, 0, 2, 3, 60 + 60 + 600 * 3)]


def test_stops_before_the_first_report_are_unknown(ready):
    report(ready, at(14), stop(4, 120))
    build_day(ready, DAY)
    assert day_row(ready) == [(1, 2, 0, 2, 0, 240)]


def test_only_stops_already_passed_count(ready):
    report(ready, at(12, 15), stop(1, 60))
    build_day(ready, DAY)
    assert day_row(ready) == [(1, 2, 0, 2, 0, 120)]


def test_abandoned_forecast_is_ignored_but_passed_stop_is_kept(ready):
    report(ready, at(12, 5), stop(1, 60), stop(4, 1200))
    report(ready, at(14), stop(2, 120))
    build_day(ready, DAY)
    assert day_row(ready) == [(1, 5, 0, 5, 0, 60 + 120 * 4)]


def test_skipped_stop_is_left_out_and_delay_continues(ready):
    report(ready, at(14), stop(1, 60), stop(2, None, schedule_relationship="SKIPPED"))
    build_day(ready, DAY)
    assert day_row(ready) == [(1, 4, 0, 4, 0, 240)]


def test_no_data_stops_the_inheritance(ready):
    report(ready, at(14), stop(1, 60), stop(2, None, schedule_relationship="NO_DATA"))
    build_day(ready, DAY)
    assert day_row(ready) == [(1, 1, 0, 1, 0, 60)]


@pytest.mark.parametrize("delay,expected", [(-61, (1, 0, 0)), (-60, (0, 1, 0)), (300, (0, 1, 0)), (301, (0, 0, 1))])
def test_on_time_limits(ready, delay, expected):
    report(ready, at(14), stop(5, delay))
    build_day(ready, DAY)
    assert day_row(ready)[0][2:5] == expected


def test_predicted_time_becomes_a_delay(ready):
    report(ready, at(14), stop(5, None, arrival={"time": str(at(12, 50))}))
    build_day(ready, DAY)
    assert day_row(ready) == [(1, 1, 0, 0, 1, 600)]


def test_departure_delay_is_what_the_next_stop_inherits(ready):
    report(ready, at(14), stop(4, 60, departure={"delay": 400}))
    build_day(ready, DAY)
    assert day_row(ready) == [(1, 2, 0, 1, 1, 460)]


def test_all_zero_trip_is_untracked(ready):
    report(ready, at(14), stop(1, 0), stop(3, 0))
    assert build_day(ready, DAY)["untracked_trips"] == (1.0, False, False)
    assert day_row(ready) == []


def test_absurd_delay_is_counted_but_not_averaged(ready):
    report(ready, at(14), stop(4, 60), stop(5, -8636))
    assert build_day(ready, DAY)["suspicious_delays"][:2] == (0.5, False)
    assert day_row(ready) == [(1, 1, 0, 1, 0, 60)]


def test_trams_and_cancelled_trips_are_left_out(ready):
    plan(ready, "T2", "L1")
    plan(ready, "T3")
    report(ready, at(14), stop(1, 60), trip_id="T2", route_id="L1")
    report(ready, at(14), stop(1, 60), trip_id="T3", schedule_relationship="CANCELED")
    build_day(ready, DAY)
    assert day_row(ready) == []


def test_running_twice_gives_the_same_result(ready):
    report(ready, at(14), stop(1, 60))
    build_day(ready, DAY)
    first = day_row(ready)
    build_day(ready, DAY)
    assert day_row(ready) == first != []


def test_after_midnight_belongs_to_the_service_day(ready):
    plan(ready, "N1", start=24 * 3600 + 1800)
    report(ready, at(0) + 26 * 3600, stop(1, 60), trip_id="N1")
    build_day(ready, DAY)
    assert ready.execute("SELECT service_date, hour, stops FROM mart.route_hour ORDER BY hour").fetchall() == [
        (DAY, 0, 3), (DAY, 1, 2)]


def test_hours_are_right_when_clocks_change(ready):
    spring = date(2026, 3, 29)  # Dublin moves to UTC+1 at 01:00
    body = feed(trip(stops=[stop(1, 60)], start_date="20260329"), at=int(datetime(2026, 3, 29, 13, tzinfo=UTC).timestamp()))
    store.save_trip_updates(ready, datetime.now(UTC), parse_trip_updates(body), body)
    build_day(ready, spring)
    assert ready.execute("SELECT hour, stops FROM mart.route_hour").fetchall() == [(12, 5)]


def test_day_without_data_does_not_crash(ready):
    results = build_day(ready, DAY)
    assert results["collected_time"] == (0.0, False, False)
    assert [name for name, _, critical in problems(ready, DAY) if critical] == []


def test_missing_timetable_is_critical(ready):
    report(ready, at(14), stop(1, 60), trip_id="UNKNOWN")
    build_day(ready, DAY)
    assert problems(ready, DAY)[0] == ("trips_without_timetable", 1.0, True)


def test_ranking_needs_enough_trips(ready):
    for number in range(20):
        ready.execute("INSERT INTO mart.route_day VALUES (%s, 'R1', 1, 10, 0, 6, 4, 1200)", (DAY - timedelta(number),))
    assert ready.execute("SELECT * FROM mart.route_ranking").fetchall() == []
    ready.execute("UPDATE mart.route_day SET trips = 10")
    assert ready.execute("SELECT position, short_name, trips, late_pct, average_delay_min FROM mart.route_ranking"
                         ).fetchall() == [(1, "46A", 70, 40, 2)]
