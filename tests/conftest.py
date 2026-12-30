import json
import os

import psycopg
import pytest

from busdelays import store


@pytest.fixture(scope="session")
def database():
    """A database of its own, so tests never touch collected data."""
    url = os.environ["TEST_DATABASE_URL"]
    admin, name = url.rsplit("/", 1)
    assert name.endswith("_test")
    with psycopg.connect(f"{admin}/postgres", autocommit=True) as conn:
        conn.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        conn.execute(f'CREATE DATABASE "{name}"')
    return url


@pytest.fixture
def conn(database):
    with psycopg.connect(database, autocommit=True) as conn:
        conn.execute("DROP SCHEMA IF EXISTS raw, core, ref, mart, app CASCADE")
        store.create_schema(conn)
        yield conn


NOW = 1798651729  # 2026-12-30 17:28:49 UTC


def feed(*entities, at=NOW):
    return json.dumps({"header": {"timestamp": str(at)}, "entity": list(entities)}).encode()


def trip(trip_id="T1", stops=(), **fields):
    info = {"trip_id": trip_id, "start_date": "20261230", "start_time": "17:00:00", "route_id": "R1",
            "direction_id": 0, "schedule_relationship": "SCHEDULED", **fields}
    return {"trip_update": {"trip": {k: v for k, v in info.items() if v is not None},
                            "stop_time_update": list(stops)}}


def stop(sequence=1, delay=60, **fields):
    return {"stop_sequence": sequence, "stop_id": f"S{sequence}",
            "arrival": {} if delay is None else {"delay": delay}, **fields}


def bus(vehicle_id="1", latitude=53.35, longitude=-6.26, at=NOW):
    return {"vehicle": {"vehicle": {"id": vehicle_id}, "timestamp": str(at),
                        "position": {"latitude": latitude, "longitude": longitude}}}
