"""Turn NTA responses into plain rows. No network and no database here."""
import json
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

# Rough box around Ireland. Some vehicles report latitude 0.
LATITUDE = (51.2, 55.6)
LONGITUDE = (-11.0, -5.2)


@dataclass(frozen=True)
class Trip:
    service_date: date
    trip_id: str
    route_id: str | None
    direction_id: int | None
    start_time: str | None
    status: str


@dataclass(frozen=True)
class StopDelay:
    service_date: date
    trip_id: str
    stop_sequence: int
    stop_id: str
    status: str
    arrival_delay: int | None
    departure_delay: int | None
    arrival_at: datetime | None
    departure_at: datetime | None


@dataclass(frozen=True)
class Vehicle:
    vehicle_id: str
    trip_id: str | None
    route_id: str | None
    latitude: float
    longitude: float
    bearing: float | None
    position_at: datetime


@dataclass(frozen=True)
class TripUpdates:
    feed_at: datetime
    entities: int
    skipped: int
    trips: list[Trip]
    stops: list[StopDelay]


@dataclass(frozen=True)
class Vehicles:
    feed_at: datetime
    entities: int
    skipped: int
    vehicles: list[Vehicle]


def _moment(value):
    return datetime.fromtimestamp(int(value), UTC) if value else None


def _open(body):
    data = json.loads(body)
    feed_at = _moment(data["header"]["timestamp"])
    if feed_at is None:
        raise ValueError("feed without timestamp")
    return feed_at, data.get("entity", [])


def _service_date(text, feed_at):
    """The service day, or None when it is missing or far from the feed date."""
    try:
        day = datetime.strptime(text or "", "%Y%m%d").date()
    except ValueError:
        return None
    return day if abs(day - feed_at.date()) <= timedelta(days=2) else None


def parse_trip_updates(body):
    feed_at, entities = _open(body)
    trips, stops, skipped = {}, {}, 0
    for entity in entities:
        update = entity.get("trip_update", {})
        trip = update.get("trip", {})
        day, trip_id = _service_date(trip.get("start_date"), feed_at), trip.get("trip_id")
        if day is None or not trip_id:
            skipped += 1  # extra trips come without an id, so they match no route
            continue
        trips[day, trip_id] = Trip(
            day, trip_id, trip.get("route_id") or None, trip.get("direction_id"),
            trip.get("start_time"), trip.get("schedule_relationship", "SCHEDULED"),
        )
        for stop in update.get("stop_time_update", []):
            if "stop_sequence" not in stop or not stop.get("stop_id"):
                continue
            arrival, departure = stop.get("arrival", {}), stop.get("departure", {})
            stops[day, trip_id, stop["stop_sequence"]] = StopDelay(
                day, trip_id, stop["stop_sequence"], stop["stop_id"],
                stop.get("schedule_relationship", "SCHEDULED"),
                arrival.get("delay"), departure.get("delay"),
                _moment(arrival.get("time")), _moment(departure.get("time")),
            )
    return TripUpdates(feed_at, len(entities), skipped, list(trips.values()), list(stops.values()))


def parse_vehicles(body):
    feed_at, entities = _open(body)
    vehicles, skipped = {}, 0
    for entity in entities:
        item = entity.get("vehicle", {})
        position, trip = item.get("position", {}), item.get("trip", {})
        vehicle_id = item.get("vehicle", {}).get("id")
        latitude, longitude = position.get("latitude", 0), position.get("longitude", 0)
        inside = LATITUDE[0] <= latitude <= LATITUDE[1] and LONGITUDE[0] <= longitude <= LONGITUDE[1]
        if not vehicle_id or not item.get("timestamp") or not inside:
            skipped += 1
            continue
        vehicles[vehicle_id] = Vehicle(
            vehicle_id, trip.get("trip_id"), trip.get("route_id") or None,
            latitude, longitude, position.get("bearing"), _moment(item["timestamp"]),
        )
    return Vehicles(feed_at, len(entities), skipped, list(vehicles.values()))
