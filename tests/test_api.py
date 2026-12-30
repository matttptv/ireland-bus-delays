import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta

import pytest
import redis
from fastapi.testclient import TestClient

from busdelays.api import access
from busdelays.api.app import create_app

SITE = "https://bus.example"
LOGIN = {"email": "Ana@Example.com", "password": "a long password"}


@pytest.fixture
def app(conn, database):
    url = os.environ["TEST_REDIS_URL"]
    redis.Redis.from_url(url).flushdb()
    return create_app(database, url, [SITE])


@pytest.fixture
def api(app):
    with TestClient(app, base_url="https://testserver") as client:
        yield client


@pytest.fixture
def other(app, api):
    return TestClient(app, base_url="https://testserver")


@pytest.fixture
def data(conn):
    conn.execute("""INSERT INTO ref.route VALUES
        ('R1', 'A', '39A', 'Ongar - UCD', 3), ('R2', 'A', '39', 'Ongar - City', 3), ('L1', 'L', 'Red', 'Tram', 0)""")
    conn.execute("INSERT INTO ref.stop VALUES ('S1', NULL, 'First', 53, -6), ('S2', NULL, 'Second', 53, -6)")
    conn.execute("INSERT INTO ref.trip VALUES ('T1', 'R1', 'UCD', 0)")
    conn.execute("INSERT INTO ref.stop_time VALUES ('T1', 1, 'S1', 0, 0), ('T1', 2, 'S2', 60, 60)")
    day = date(2026, 12, 30)
    conn.execute("INSERT INTO core.trip VALUES (%s, 'T1', 'R1', 0, '00:00:00', 'SCHEDULED', now(), now())", (day,))
    conn.execute("INSERT INTO mart.route_day VALUES (%s, 'R1', 20, 100, 10, 50, 40, 24000), "
                 "(%s, 'R2', 30, 100, 0, 90, 10, 6000)", (day, day))
    conn.execute("INSERT INTO mart.route_hour VALUES (%s, 'R1', 8, 100, 10, 50, 40, 24000)", (day,))
    conn.execute("INSERT INTO mart.stop_day VALUES (%s, 'S1', 'R1', 20, 0, 10, 10, 6000)", (day,))
    conn.execute("INSERT INTO ref.route_line VALUES ('R1', 0, '{-62600,533500,-62700,533600}')")
    return conn


def test_ranking_and_order(api, data):
    first = api.get("/api/v1/routes").json()
    assert [(r["position"], r["name"], r["late_pct"], r["average_delay_s"]) for r in first] == [
        (1, "39A", 40.0, 240), (2, "39", 10.0, 60)]
    assert [r["name"] for r in api.get("/api/v1/routes?sort=on_time").json()] == ["39", "39A"]
    assert api.get("/api/v1/routes?sort=drop").status_code == 422


def test_summary(api, data):
    body = api.get("/api/v1/summary").json()
    assert (body["trips"], body["stops"], body["late_pct"], body["last_day"]) == (50, 200, 25.0, "2026-12-30")


def test_route_detail(api, data):
    body = api.get("/api/v1/routes/R1").json()
    assert body["ranking"]["position"] == 1
    assert body["hours"] == [{"hour": 8, "stops": 100, "late_pct": 40.0}]
    assert body["directions"][0]["towards"] == "UCD"
    assert [(s["name"], s["buses"], s["average_delay_s"]) for s in body["directions"][0]["stops"]] == [
        ("First", 20, 300), ("Second", 0, None)]


@pytest.mark.parametrize("route", ["NOPE", "L1", "%27%3B--"])
def test_unknown_route_or_tram_is_not_found(api, data, route):
    assert api.get(f"/api/v1/routes/{route}").status_code == 404


def test_search(api, data):
    assert [r["name"] for r in api.get("/api/v1/search?q=39a").json()] == ["39A"]
    assert [r["name"] for r in api.get("/api/v1/search?q=39").json()] == ["39", "39A"]
    assert [r["name"] for r in api.get("/api/v1/search?q=ucd").json()] == ["39A"]
    assert api.get("/api/v1/search?q=%25").json() == api.get("/api/v1/search?q=red").json() == []


def test_vehicles_have_live_delay_and_old_ones_are_hidden(api, data):
    now = datetime.now(UTC)
    today = data.execute("SELECT (now() AT TIME ZONE 'Europe/Dublin')::date").fetchone()[0]
    data.execute("DELETE FROM core.trip")
    data.execute("INSERT INTO core.trip VALUES (%s, 'T1', 'R1', 0, '00:00:00', 'SCHEDULED', now(), now() + interval '1 day')", (today,))
    from busdelays.store import _create_partition
    _create_partition(data, today)
    data.execute("INSERT INTO core.stop_delay VALUES (%s, 'T1', 1, 'S1', 'SCHEDULED', 90, 90, NULL, NULL, now())", (today,))
    for name, trip, age in (("1", "T1", 0), ("2", None, 1), ("3", "T1", 11)):
        data.execute("INSERT INTO core.vehicle VALUES (%s, %s, NULL, 53.3, -6.2, NULL, %s)",
                     (name, trip, now - timedelta(minutes=age)))
    body = api.get("/api/v1/vehicles").json()
    assert sorted((v["route"] or "", v["delay_s"]) for v in body["vehicles"]) == [("", None), ("39A", 90)]


def test_empty_database_answers(api):
    assert api.get("/api/v1/summary").json()["late_pct"] is None
    assert api.get("/api/v1/vehicles").json() == {"updated_at": None, "vehicles": []}
    for path in ("routes", "lines", "quality"):
        assert api.get(f"/api/v1/{path}").json() == []


@pytest.mark.parametrize("path", ["routes/%00", "search?q=%00"])
def test_nul_character_is_refused(api, path):
    assert api.get(f"/api/v1/{path}").status_code == 422


def test_anonymous_limit(api, monkeypatch):
    monkeypatch.setattr(access, "ANONYMOUS_PER_MINUTE", 2)
    assert [api.get("/api/v1/lines").status_code for _ in range(3)] == [200, 200, 429]
    assert int(api.get("/api/v1/lines").headers["retry-after"]) > 0


def test_reads_work_without_redis_but_sign_in_waits(conn, database):
    with TestClient(create_app(database, "redis://127.0.0.1:1/0"), base_url="https://testserver") as api:
        assert api.get("/api/v1/routes").status_code == 200
        assert api.post("/api/v1/session", json=LOGIN).status_code == 503


def test_account_cycle(api, conn):
    made = api.post("/api/v1/account", json=LOGIN)
    assert (made.status_code, made.json()) == (201, {"email": "ana@example.com"})
    cookie = made.headers["set-cookie"].lower()
    assert "httponly" in cookie and "secure" in cookie and "samesite=lax" in cookie
    assert api.get("/api/v1/account").json() == {"email": "ana@example.com"}
    old = api.cookies["session"]
    assert api.delete("/api/v1/session").status_code == 204
    assert api.get("/api/v1/account").status_code == 401
    assert api.get("/api/v1/account", headers={"cookie": f"session={old}"}).status_code == 401
    assert api.post("/api/v1/session", json=LOGIN).status_code == 200
    saved = str(conn.execute("SELECT * FROM app.account, app.session").fetchall())
    assert LOGIN["password"] not in saved and api.cookies["session"] not in saved


def test_same_email_and_weak_password_are_refused(api):
    api.post("/api/v1/account", json=LOGIN)
    assert api.post("/api/v1/account", json={**LOGIN, "email": "ANA@example.com"}).status_code == 409
    assert api.post("/api/v1/account", json={"email": "b@example.com", "password": "short"}).status_code == 422
    assert api.post("/api/v1/account", json={"email": "nope", "password": "a long password"}).status_code == 422


def test_wrong_password_and_unknown_email_look_the_same(api):
    api.post("/api/v1/account", json=LOGIN)
    wrong = api.post("/api/v1/session", json={**LOGIN, "password": "another password"})
    unknown = api.post("/api/v1/session", json={**LOGIN, "email": "x@example.com"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_guessing_passwords_is_stopped(api):
    api.post("/api/v1/account", json=LOGIN)
    bad = {**LOGIN, "password": "another password"}
    assert [api.post("/api/v1/session", json=bad).status_code for _ in range(11)] == [401] * 10 + [429]
    assert api.post("/api/v1/session", json=LOGIN).status_code == 429


def test_expired_session(api, conn):
    api.post("/api/v1/account", json=LOGIN)
    conn.execute("UPDATE app.session SET expires_at = now()")
    assert api.get("/api/v1/account").status_code == 401


def test_another_site_cannot_act_for_the_visitor(api):
    api.post("/api/v1/account", json=LOGIN, headers={"origin": SITE})
    assert api.post("/api/v1/keys", json={"name": "x"}, headers={"origin": "https://evil.example"}).status_code == 403
    assert api.post("/api/v1/keys", json={"name": "x"}, headers={"origin": SITE}).status_code == 201


def test_favourites_belong_to_each_account(api, other, data):
    api.post("/api/v1/account", json=LOGIN)
    other.post("/api/v1/account", json={**LOGIN, "email": "bob@example.com"})
    assert [api.put("/api/v1/favourites/R1").status_code for _ in range(2)] == [204, 204]
    assert api.put("/api/v1/favourites/NOPE").status_code == 404
    assert [f["name"] for f in api.get("/api/v1/favourites").json()] == ["39A"]
    assert other.get("/api/v1/favourites").json() == []
    other.delete("/api/v1/favourites/R1")
    assert len(api.get("/api/v1/favourites").json()) == 1


def test_key_raises_the_limit_and_can_be_deleted(api, other, conn, monkeypatch):
    monkeypatch.setattr(access, "ANONYMOUS_PER_MINUTE", 0)
    api.post("/api/v1/account", json=LOGIN)
    made = api.post("/api/v1/keys", json={"name": " Laptop "}).json()
    assert made["name"] == "Laptop" and "key" not in api.get("/api/v1/keys").json()[0]
    assert made["key"] not in str(conn.execute("SELECT * FROM app.api_key").fetchall())
    asked = other.get("/api/v1/lines", headers={"x-api-key": made["key"]})
    assert (asked.status_code, asked.headers["ratelimit-limit"]) == (200, "300")
    assert other.get("/api/v1/lines").status_code == 429
    other.post("/api/v1/account", json={**LOGIN, "email": "bob@example.com"})
    assert other.delete(f"/api/v1/keys/{made['key_id']}").status_code == 404
    assert api.delete(f"/api/v1/keys/{made['key_id']}").status_code == 204
    assert other.get("/api/v1/lines", headers={"x-api-key": made["key"]}).status_code == 401


def test_key_maximum_holds_with_requests_at_once(api):
    api.post("/api/v1/account", json=LOGIN)
    with ThreadPoolExecutor(8) as pool:
        codes = list(pool.map(lambda n: api.post("/api/v1/keys", json={"name": str(n)}).status_code, range(8)))
    assert sorted(codes) == [201] * 5 + [409] * 3


def test_delete_account_needs_password_and_removes_everything(api, data):
    api.post("/api/v1/account", json=LOGIN)
    api.put("/api/v1/favourites/R1")
    api.post("/api/v1/keys", json={"name": "x"})
    assert api.request("DELETE", "/api/v1/account", json={"password": "wrong"}).status_code == 403
    assert api.request("DELETE", "/api/v1/account", json={"password": LOGIN["password"]}).status_code == 204
    left = data.execute("""SELECT (SELECT count(*) FROM app.account) + (SELECT count(*) FROM app.session)
        + (SELECT count(*) FROM app.api_key) + (SELECT count(*) FROM app.favourite)""").fetchone()[0]
    assert left == 0


@pytest.mark.parametrize("method,path", [("GET", "account"), ("GET", "favourites"), ("PUT", "favourites/R1"),
                                         ("DELETE", "favourites/R1"), ("GET", "keys"), ("POST", "keys"),
                                         ("DELETE", "keys/1"), ("DELETE", "account")])
def test_private_paths_need_sign_in(api, method, path):
    assert api.request(method, f"/api/v1/{path}", json={"name": "x", "password": "x"}).status_code == 401
