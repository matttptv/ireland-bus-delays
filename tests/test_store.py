from datetime import UTC, datetime, timedelta

from busdelays import store
from busdelays.parse import parse_trip_updates, parse_vehicles
from conftest import NOW, bus, feed, stop, trip

MOMENT = datetime.fromtimestamp(NOW, UTC)


def save(conn, *entities, at=NOW):
    body = feed(*entities, at=at)
    store.save_trip_updates(conn, MOMENT, parse_trip_updates(body), body)


def delays(conn):
    return conn.execute("SELECT arrival_delay FROM core.stop_delay ORDER BY trip_id, stop_sequence").fetchall()


def test_saving_twice_does_not_duplicate(conn):
    save(conn, trip(stops=[stop()]))
    save(conn, trip(stops=[stop()]))
    assert delays(conn) == [(60,)]
    assert conn.execute("SELECT count(*) FROM raw.poll").fetchone() == (2,)


def test_newer_value_replaces_older(conn):
    save(conn, trip(stops=[stop(delay=60)]))
    save(conn, trip(stops=[stop(delay=300)]), at=NOW + 120)
    assert delays(conn) == [(300,)]


def test_late_response_does_not_overwrite_newer(conn):
    save(conn, trip(stops=[stop(delay=300)]), at=NOW + 120)
    save(conn, trip(stops=[stop(delay=60)]))
    assert delays(conn) == [(300,)]


def test_missing_delay_does_not_erase_known_one(conn):
    save(conn, trip(stops=[stop(delay=60)]))
    save(conn, trip(stops=[stop(delay=None, schedule_relationship="NO_DATA")]), at=NOW + 120)
    assert delays(conn) == [(60,)]


def test_last_seen_moves_even_when_delay_does_not_change(conn):
    save(conn, trip(stops=[stop()]))
    save(conn, trip(stops=[stop()]), at=NOW + 120)
    first, last = conn.execute("SELECT first_seen, last_seen FROM core.trip").fetchone()
    assert last - first == timedelta(seconds=120)


def test_same_trip_on_two_days_gets_two_partitions(conn):
    save(conn, trip(stops=[stop()]), trip(stops=[stop()], start_date="20261231"))
    assert conn.execute("SELECT count(DISTINCT tableoid) FROM core.stop_delay").fetchone() == (2,)


def test_feed_without_trips_is_saved(conn):
    save(conn)
    assert conn.execute("SELECT ok, entities FROM raw.poll").fetchone() == (True, 0)


def test_vehicle_keeps_latest_position(conn):
    for at, latitude in ((NOW, 53.1), (NOW + 60, 53.2), (NOW + 30, 53.3)):
        body = feed(bus(latitude=latitude, at=at), at=at)
        store.save_vehicles(conn, MOMENT, parse_vehicles(body), body)
    assert conn.execute("SELECT latitude FROM core.vehicle").fetchall() == [(53.2,)]


def test_purge_drops_bodies_and_keeps_log(conn):
    save(conn, trip())
    assert store.purge_raw(conn, MOMENT) == 0
    assert store.purge_raw(conn, MOMENT + timedelta(seconds=1)) == 1
    assert conn.execute("SELECT count(*), count(body_gz) FROM raw.poll").fetchone() == (1, 0)


def reported(conn):
    return dict(conn.execute("SELECT stop_sequence, last_reported FROM core.stop_delay").fetchall())


def test_stop_that_leaves_the_feed_is_marked_and_can_return(conn):
    save(conn, trip(stops=[stop(1), stop(2)]))
    save(conn, trip(stops=[stop(1)]), at=NOW + 120)
    save(conn, trip(stops=[stop(1)]), at=NOW + 240)
    assert reported(conn) == {1: None, 2: MOMENT}
    save(conn, trip(stops=[stop(1), stop(2)]), at=NOW + 360)
    assert reported(conn) == {1: None, 2: None}


def test_late_response_does_not_replace_a_value_that_stayed_the_same(conn):
    save(conn, trip(stops=[stop(delay=300)]))
    save(conn, trip(stops=[stop(delay=300)]), at=NOW + 240)
    save(conn, trip(stops=[stop(delay=60)]), at=NOW + 120)
    assert delays(conn) == [(300,)]


def test_new_time_replaces_old_delay(conn):
    save(conn, trip(stops=[stop(delay=60)]))
    save(conn, trip(stops=[stop(delay=None, arrival={"time": str(NOW)})]), at=NOW + 120)
    assert conn.execute("SELECT arrival_delay, arrival_at FROM core.stop_delay").fetchall() == [(None, MOMENT)]
