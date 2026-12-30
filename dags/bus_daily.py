"""Every morning: timetable, summaries and quality checks of the day before."""
from datetime import date, timedelta

import pendulum
from airflow.sdk import dag, get_current_context, task

TIMETABLE_URL = "https://files.mobilitydatabase.org/tld-5901/latest.zip"
TIMETABLE = "/opt/state/gtfs.zip"
DUBLIN = "Europe/Dublin"


def service_day():
    """The day before the run, or the `day` chosen in a manual run."""
    context = get_current_context()
    if context["params"].get("day"):
        return date.fromisoformat(context["params"]["day"])
    run = context["dag_run"]
    return pendulum.instance(run.logical_date or run.run_after).in_timezone(DUBLIN).date() - timedelta(days=1)


def connect():
    import psycopg

    from busdelays import config
    return psycopg.connect(config.database_url(), autocommit=True)


@dag(
    schedule="0 5 * * *",
    start_date=pendulum.datetime(2026, 12, 31, tz=DUBLIN),
    catchup=True,  # if the computer was off, the missed days run when it comes back
    max_active_runs=1,
    params={"day": None},
    default_args={"retries": 3, "retry_delay": timedelta(minutes=5)},
    tags=["bus"],
)
def bus_daily():
    @task
    def refresh_timetable():
        """Yesterday's trips can vanish from a new timetable, so save their times from the old one first."""
        from pathlib import Path

        from busdelays import schedule, store
        with connect() as conn:
            store.create_schema(conn)
            if Path(TIMETABLE).exists():
                schedule.load_stop_times(conn, TIMETABLE, service_day())
            changed = schedule.download(TIMETABLE_URL, TIMETABLE)
            print("Timetable", "changed" if changed else "is the same", schedule.load_schedule(conn, TIMETABLE))
            # The live map needs the times of the trips that are about to run.
            today = pendulum.today(DUBLIN).date()
            planned = schedule.scheduled_trips(TIMETABLE, [today, today + timedelta(days=1)])
            print("Trips with new times:", schedule.load_stop_times(conn, TIMETABLE, service_day(), planned))

    @task
    def build_summaries():
        from busdelays import summary
        with connect() as conn:
            for name, (value, passed, _) in summary.build_day(conn, service_day()).items():
                print(f"{'ok  ' if passed else 'FAIL'} {name}: {value:.4f}")

    @task(retries=0)
    def check_quality():
        """Critical problems stop here in red. The others are only reported."""
        from busdelays import summary
        with connect() as conn:
            failed = summary.problems(conn, service_day())
        for name, value, critical in failed:
            print("CRITICAL" if critical else "warning", name, round(value, 4))
        if any(critical for _, _, critical in failed):
            raise ValueError("Critical quality check failed")

    refresh_timetable() >> build_summaries() >> check_quality()


bus_daily()
