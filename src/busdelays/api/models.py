from datetime import date, datetime
from typing import Annotated

from pydantic import BaseModel, EmailStr, Field, StringConstraints


class Summary(BaseModel):
    updated_at: datetime | None = Field(description="Time of the latest bus position")
    first_day: date | None
    last_day: date | None
    trips: int
    stops: int
    early_pct: float | None
    on_time_pct: float | None
    late_pct: float | None = Field(description="Stops reached more than 5 minutes late")
    slots_today: list[int] = Field(description="Ten-minute slots with data today, counted from midnight")


class RouteName(BaseModel):
    route_id: str
    name: str
    between: str | None


class Route(RouteName):
    position: int = Field(description="1 is the route that is late most often")
    trips: int
    stops: int
    early_pct: float
    on_time_pct: float
    late_pct: float
    average_delay_s: int


class Stop(BaseModel):
    stop_id: str
    name: str
    buses: int = Field(description="Buses recorded. Zero means no data")
    average_delay_s: int | None


class Direction(BaseModel):
    direction_id: int
    towards: str | None
    stops: list[Stop]


class Hour(BaseModel):
    hour: int
    stops: int
    late_pct: float


class RouteDetail(RouteName):
    ranking: Route | None = Field(description="Empty when there are fewer than 20 trips")
    directions: list[Direction]
    hours: list[Hour]


class Vehicle(BaseModel):
    latitude: float
    longitude: float
    route_id: str | None
    route: str | None
    towards: str | None
    delay_s: int | None = Field(description="Empty when the operator reports no delay")


class Vehicles(BaseModel):
    updated_at: datetime | None
    vehicles: list[Vehicle]


class Line(BaseModel):
    route_id: str
    points: list[int] = Field(description="Longitude and latitude in turns, times 10,000")


class Check(BaseModel):
    service_date: date
    name: str
    value: float
    passed: bool


class Credentials(BaseModel):
    email: Annotated[EmailStr, Field(max_length=254)]
    password: str = Field(min_length=10, max_length=128)


class AccountInfo(BaseModel):
    email: str


class Password(BaseModel):
    password: str = Field(max_length=128)


class KeyName(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class Key(BaseModel):
    key_id: int
    name: str
    hint: str = Field(description="Last characters of the key")
    created_at: datetime


class NewKey(Key):
    key: str = Field(description="Shown only once")
