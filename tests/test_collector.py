from datetime import UTC, datetime, timedelta

import pytest
import requests

from busdelays import client, collector
from conftest import feed, stop, trip

NOW = datetime(2026, 12, 30, 12, tzinfo=UTC)


def test_wait_grows_and_has_a_limit():
    assert [collector.next_wait(n) for n in (0, 1, 2, 3, 4, 5, 500)] == [61, 61, 122, 244, 488, 600, 600]


def test_wait_respects_the_server_but_never_goes_below_the_limit():
    assert collector.next_wait(1, retry_after=900) == 900
    assert collector.next_wait(1, retry_after=1) == 61


def test_feeds_take_turns():
    assert [collector.next_feed(f) for f in (None, "TripUpdates", "Vehicles")] == [
        "TripUpdates", "Vehicles", "TripUpdates"]


@pytest.mark.parametrize("ago,expected", [(None, 0), (10, 51), (500, 0), (-3600, 61)])
def test_restart_respects_the_previous_request(ago, expected):
    last = None if ago is None else NOW - timedelta(seconds=ago)
    assert collector.first_wait(last, NOW) == expected


def test_good_response_is_saved(conn):
    assert collector.poll(conn, "TripUpdates", "k", lambda *_: feed(trip(stops=[stop()]))) == (True, None)
    assert conn.execute("SELECT count(*) FROM core.stop_delay").fetchone() == (1,)


def test_failure_is_recorded_and_does_not_raise(conn):
    def fail(*_):
        raise client.FeedError("HTTP 429", 429, 120)
    assert collector.poll(conn, "Vehicles", "k", fail) == (False, 120)
    assert conn.execute("SELECT ok, http_status, error FROM raw.poll").fetchone() == (False, 429, "HTTP 429")


@pytest.mark.parametrize("body", [b"<html>", b"{}", b"[]", b'{"header": null}'])
def test_unreadable_response_is_recorded(conn, body):
    assert collector.poll(conn, "TripUpdates", "k", lambda *_: body) == (False, None)
    assert conn.execute("SELECT ok FROM raw.poll").fetchone() == (False,)


def test_run_waits_between_requests_and_alternates(conn, monkeypatch):
    clock, calls = [1000.0], []

    def sleep(seconds):
        clock[0] += seconds

    def poll(_conn, name, _key):
        calls.append((name, clock[0]))
        clock[0] += 5  # a slow response counts towards the interval
        if len(calls) == 5:
            raise KeyboardInterrupt
        return len(calls) != 2, None

    monkeypatch.setattr(collector.time, "sleep", sleep)
    monkeypatch.setattr(collector.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(collector, "poll", poll)
    with pytest.raises(KeyboardInterrupt):
        collector.run(conn, "k", 3, {})
    assert [name for name, _ in calls] == ["TripUpdates", "Vehicles"] * 2 + ["TripUpdates"]
    gaps = [b - a for (_, a), (_, b) in zip(calls, calls[1:])]
    assert gaps == [61, 61, 61, 61]


def test_error_message_never_contains_the_key(monkeypatch):
    def fail(*_, **kwargs):
        raise requests.ConnectionError(f"failed with {kwargs['headers']}")
    monkeypatch.setattr(client.requests, "get", fail)
    with pytest.raises(client.FeedError) as caught:
        client.fetch("Vehicles", "secret-key")
    assert "secret-key" not in str(caught.value)


def test_value_the_database_rejects_is_recorded(conn):
    body = feed(trip(stops=[stop(delay=10**12)]))
    assert collector.poll(conn, "TripUpdates", "k", lambda *_: body) == (False, None)
    assert conn.execute("SELECT ok, error FROM raw.poll").fetchall() == [(False, "not saved: NumericValueOutOfRange")]
