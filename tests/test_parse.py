from datetime import date

import pytest

from busdelays.parse import parse_trip_updates, parse_vehicles
from conftest import NOW, bus, feed, stop, trip


def test_reads_trip_and_delay():
    result = parse_trip_updates(feed(trip(stops=[stop(delay=240)])))
    assert (result.trips[0].service_date, result.trips[0].route_id) == (date(2026, 12, 30), "R1")
    assert result.stops[0].arrival_delay == 240


def test_zero_delay_is_not_missing_delay():
    result = parse_trip_updates(feed(trip(stops=[stop(1, 0), stop(2, None)])))
    assert [s.arrival_delay for s in result.stops] == [0, None]


def test_extra_trip_without_id_is_counted_not_stored():
    result = parse_trip_updates(feed(trip(trip_id=None, route_id="", schedule_relationship="ADDED"), trip()))
    assert (result.entities, result.skipped, len(result.trips)) == (2, 1, 1)


def test_keeps_predicted_time_when_there_is_no_delay():
    result = parse_trip_updates(feed(trip(stops=[stop(delay=None, arrival={"time": str(NOW)})])))
    assert result.stops[0].arrival_delay is None
    assert result.stops[0].arrival_at.timestamp() == NOW


def test_repeated_stop_keeps_the_last():
    result = parse_trip_updates(feed(trip(stops=[stop(1, 10), stop(1, 20)])))
    assert [s.arrival_delay for s in result.stops] == [20]


@pytest.mark.parametrize("day", [None, "", "abc", "20200101"])
def test_bad_service_date_is_skipped(day):
    assert parse_trip_updates(feed(trip(start_date=day))).skipped == 1


def test_position_outside_ireland_is_skipped():
    result = parse_vehicles(feed(bus("1"), bus("2", latitude=0.000038, longitude=0)))
    assert ([v.vehicle_id for v in result.vehicles], result.skipped) == (["1"], 1)


def test_empty_feed_is_valid():
    assert parse_vehicles(feed()).vehicles == []


@pytest.mark.parametrize("body", [b"", b"<html>", b"{}"])
def test_unreadable_body_raises(body):
    with pytest.raises((ValueError, KeyError)):
        parse_trip_updates(body)
