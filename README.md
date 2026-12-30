# Ireland Bus Delays

[![Tests](https://github.com/matttptv/ireland-bus-delays/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/matttptv/ireland-bus-delays/actions/workflows/tests.yml)

Which bus routes in Ireland run late, at what time, and where along the way? This project collects live data from the National Transport Authority (NTA) all day, builds its own history of delays and shows it on a website and a public API.

![Live map of Dublin with a dot for each bus, larger when the bus is later](docs/images/map.jpg)

![Average delay at each stop of route 39A](docs/images/route.jpg)

The history started on 30 December 2026, so the first numbers come from a small sample. It runs on one computer and is not online yet.

## How it works

```mermaid
flowchart LR
    NTA[NTA live feed] -->|1 request a minute| C[Collector]
    GTFS[Timetable] --> A[Airflow, every morning]
    C --> DB[(PostgreSQL)]
    A <-->|summaries and checks| DB
    DB --> API[FastAPI]
    R[(Redis)] <-->|cache and limits| API
    API --> W[nginx and React site]
```

| Part | What it does | Code |
|---|---|---|
| Collector | Asks for delays and positions in turns, waits longer after errors, records every attempt | [collector.py](src/busdelays/collector.py) |
| Database | Raw answers for 3 days, the latest delay of each stop, and daily summaries. Delays are partitioned by day | [sql](sql) |
| Daily routine | Loads the timetable, rebuilds the day before and checks its quality. Running a day again gives the same result | [bus_daily.py](dags/bus_daily.py) |
| API | Ranking, routes, live buses, search, accounts, saved routes and API keys | [api](src/busdelays/api) |
| Site | Live map drawn only from the bus routes, ranking, and delay by stop and hour | [web](web) |

## What the data taught me

- **The feed lists only the stops where the delay changes,** about 9 of 47. The stops in between take the delay of the one before.
- **A forecast is not a fact.** A stop counts only after the bus has passed it, and forecasts that disappear from the feed are left out.
- **Zero at every stop means the bus is not tracked,** not that it is on time. Those trips are left out.
- **Most Bus Éireann buses outside Waterford city share only their position.** They are on the map but not in the ranking.

A bus is on time from 1 minute early to 5 minutes late. The ranking uses the last 7 days with data and only routes with at least 20 trips. Delays are NTA estimates, not measurements made by this project.

## Choices

- **One process and PostgreSQL instead of Kafka.** One request a minute does not need a streaming platform.
- **Sessions in the database instead of JWT.** Signing out works at once, and the cookie cannot be read by JavaScript.
- **If Redis stops,** public data still works, only slower. Signing in pauses, because password attempts could not be counted.
- **Each service has its own database user.** The API cannot change bus data or read the raw answers.
- **Gaps are shown.** The site says how much of the day was recorded, and shows "Paused" when the live data stops.

## Run it

You need Docker and a free key from the [NTA developer portal](https://developer.nationaltransport.ie/).

1. Copy `.env.example` to `.env`. Add your key and choose the three passwords, using only letters and numbers.
2. Start everything:

   ```
   docker compose up -d --build
   ```

3. Load the timetable for the first time. It downloads about 120 MB and takes a few minutes. After that it runs every day at 5:00.

   ```
   docker compose exec airflow airflow dags trigger bus_daily
   ```

| Address | What it is |
|---|---|
| http://localhost:8010 | Site |
| http://localhost:8010/docs | API guide |
| http://localhost:8081 | Airflow. The password is in `docker compose exec airflow cat /opt/state/passwords.json` |

The ranking stays empty until a route has 20 trips in a finished day.

## Tests

108 tests cover the collector, database, summaries and API, on a real PostgreSQL and Redis. They never call the NTA. 25 more cover the site.

```
pip install -e ".[api,dev]"
./run_tests.sh
docker build --target test web
```

The first two commands need Python 3.12 or newer and the containers running. GitHub Actions runs everything on each push, and also starts the site, API and database together.

## Not done yet

- Email confirmation and password recovery
- A public address with HTTPS

## Data

Bus data by the [National Transport Authority](https://www.nationaltransport.ie/), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). This project is not run by the NTA. The [design notes](docs/desenho.md) are in Portuguese.
