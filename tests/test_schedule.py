import zipfile

import pytest

from datetime import date

from busdelays.schedule import download, load_schedule, load_stop_times, scheduled_trips, simplify

FILES = {
    "routes.txt": "\ufeffroute_id,agency_id,route_short_name,route_type,route_long_name\nR1,A,46A,3,\"Phoenix Park, Dun Laoghaire\"\n",
    "stops.txt": "stop_id,stop_code,stop_name,stop_lat,stop_lon\nS1,,O'Connell Street,53.35,-6.26\n",
    "trips.txt": "route_id,trip_id,trip_headsign,direction_id\nR1,T1,Dun Laoghaire,0\n",
}


def archive(path, **changes):
    with zipfile.ZipFile(path, "w") as file:
        for name, text in {**FILES, **changes}.items():
            file.writestr(name, text)
    return path


def test_loads_names_and_can_run_twice(conn, tmp_path):
    path = archive(tmp_path / "a.zip")
    assert load_schedule(conn, path) == load_schedule(conn, path) == {"route": 1, "stop": 1, "trip": 1}
    assert conn.execute("SELECT short_name, long_name FROM ref.route").fetchall() == [
        ("46A", "Phoenix Park, Dun Laoghaire")]
    assert conn.execute("SELECT code, name FROM ref.stop").fetchall() == [(None, "O'Connell Street")]


def test_new_timetable_keeps_old_trips(conn, tmp_path):
    load_schedule(conn, archive(tmp_path / "a.zip"))
    load_schedule(conn, archive(tmp_path / "b.zip", **{"trips.txt": FILES["trips.txt"].replace("T1", "T2")}))
    assert conn.execute("SELECT trip_id FROM ref.trip ORDER BY 1").fetchall() == [("T1",), ("T2",)]


def test_empty_file_changes_nothing(conn, tmp_path):
    load_schedule(conn, archive(tmp_path / "a.zip"))
    broken = archive(tmp_path / "b.zip", **{"routes.txt": FILES["routes.txt"].replace("46A", "99"),
                                            "trips.txt": "route_id,trip_id,trip_headsign,direction_id\n"})
    with pytest.raises(ValueError, match="trips.txt is empty"):
        load_schedule(conn, broken)
    assert conn.execute("SELECT short_name FROM ref.route").fetchall() == [("46A",)]


TIMES = ("trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
         "T1,23:50:00,23:50:30,S1,1\nT1,25:10:00,25:10:00,S1,2\nT9,10:00:00,10:00:00,S1,1\n")


def test_loads_times_only_for_trips_seen(conn, tmp_path):
    path = archive(tmp_path / "a.zip", **{"stop_times.txt": TIMES})
    conn.execute("INSERT INTO core.trip VALUES ('2026-12-30', 'T1', 'R1', 0, '23:50:00', 'SCHEDULED', now(), now())")
    assert load_stop_times(conn, path, "2026-12-30") == 1
    assert load_stop_times(conn, path, "2026-12-30") == 0
    assert conn.execute("SELECT trip_id, arrival_s, departure_s FROM ref.stop_time ORDER BY 2").fetchall() == [
        ("T1", 85800, 85830), ("T1", 90600, 90600)]


class Response:
    def __init__(self, status_code, content=b""):
        self.status_code, self.content, self.headers = status_code, content, {"ETag": '"v1"'}

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)

    def iter_content(self, _size):
        yield self.content


def test_download_asks_only_for_changes(tmp_path):
    content = archive(tmp_path / "source.zip", **{"stop_times.txt": TIMES}).read_bytes()
    path, asked = tmp_path / "gtfs.zip", []

    def get(_url, headers, **_):
        asked.append(headers)
        return Response(304 if headers else 200, content)

    assert (download("u", path, get), download("u", path, get)) == (True, False)
    assert asked == [{}, {"If-None-Match": '"v1"'}]


@pytest.mark.parametrize("response", [Response(200, b"cut"), Response(403)])
def test_failed_download_keeps_the_old_file(tmp_path, response):
    path = tmp_path / "gtfs.zip"
    path.write_bytes(b"old")
    with pytest.raises((zipfile.BadZipFile, RuntimeError)):
        download("u", path, lambda *_, **__: response)
    assert path.read_bytes() == b"old"


SHAPES = {
    "trips.txt": "route_id,service_id,trip_id,trip_headsign,direction_id,shape_id\n"
                 "R1,W,T1,Town,0,A\nR1,W,T2,Town,0,A\nR1,X,T3,Town,0,B\n",
    "shapes.txt": "shape_id,shape_pt_lat,shape_pt_lon,shape_pt_sequence\n"
                  "A,53.2,-6.2,10\nA,53.1,-6.1,2\nA,53.0,-6.0,1\nB,1,1,1\nB,2,2,2\n",
    "calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n"
                    "W,0,0,1,0,0,0,0,20261201,20261230\nX,0,0,0,0,0,0,0,20261201,20271231\n",
    "calendar_dates.txt": "service_id,date,exception_type\nX,20270106,1\nW,20261223,2\n",
}


def test_map_line_uses_the_most_common_path_in_order(conn, tmp_path):
    path = archive(tmp_path / "a.zip", **SHAPES)
    for _ in range(2):
        assert load_schedule(conn, path)["line"] == 1
    assert conn.execute("SELECT points FROM ref.route_line").fetchall() == [([-60000, 530000, -62000, 532000],)]


def test_simplify_keeps_corners_and_loops():
    assert simplify([(0, 0), (1, 0.001), (2, 0), (2, 2)], 0.01) == [(0, 0), (2, 0), (2, 2)]
    assert simplify([(0, 0), (1, 1), (0, 0)], 0.01) == [(0, 0), (1, 1), (0, 0)]


@pytest.mark.parametrize("day,expected", [
    (date(2026, 12, 30), {"T1", "T2"}),  # a Wednesday, last day of the calendar
    (date(2026, 12, 23), set()),         # a Wednesday taken out
    (date(2026, 12, 29), set()),
    (date(2027, 1, 6), {"T3"}),          # added by exception
])
def test_scheduled_trips_follow_the_calendar(tmp_path, day, expected):
    assert scheduled_trips(archive(tmp_path / "a.zip", **SHAPES), [day]) == expected


def test_loads_times_of_planned_trips(conn, tmp_path):
    path = archive(tmp_path / "a.zip", **{"stop_times.txt": TIMES})
    assert load_stop_times(conn, path, "2026-12-30", {"T9"}) == 1
