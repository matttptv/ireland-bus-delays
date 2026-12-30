"""Asks the NTA once a minute, taking turns between delays and positions."""
import logging
import time
from datetime import UTC, datetime, timedelta

import psycopg

from . import client, config, parse, store

INTERVAL = 61  # the NTA allows one request per key every 60 seconds
MAX_WAIT = 600
LOCK = 730_146
FEEDS = {
    "TripUpdates": (parse.parse_trip_updates, store.save_trip_updates),
    "Vehicles": (parse.parse_vehicles, store.save_vehicles),
}
log = logging.getLogger("collector")


def next_wait(failures, retry_after=None):
    wait = min(INTERVAL * 2 ** min(max(failures - 1, 0), 10), MAX_WAIT)
    return max(wait, retry_after or 0)


def next_feed(previous):
    return "Vehicles" if previous == "TripUpdates" else "TripUpdates"


def first_wait(last_polled_at, now):
    """After a restart, respect the request made before it."""
    if last_polled_at is None:
        return 0
    return min(max(INTERVAL - (now - last_polled_at).total_seconds(), 0), INTERVAL)


def poll(conn, feed, key, fetch=client.fetch):
    """One request. Returns (worked, seconds the server asked us to wait)."""
    parse_body, save = FEEDS[feed]
    polled_at = datetime.now(UTC)
    try:
        body = fetch(feed, key)
        parsed = parse_body(body)
    except client.FeedError as error:
        store.save_failure(conn, feed, polled_at, str(error), error.status)
        log.warning("%s failed: %s", feed, error)
        return False, error.retry_after
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        store.save_failure(conn, feed, polled_at, f"unreadable response: {type(error).__name__}", 200)
        log.warning("%s: unreadable response", feed)
        return False, None
    try:
        save(conn, polled_at, parsed, body)
    except psycopg.OperationalError:
        raise  # the connection is gone: reconnect
    except psycopg.Error as error:
        store.save_failure(conn, feed, polled_at, f"not saved: {type(error).__name__}", 200)
        log.error("%s not saved: %s", feed, type(error).__name__)
        return False, None
    log.info("%s: %s items, %s skipped", feed, parsed.entities, parsed.skipped)
    return True, None


def run(conn, key, keep_days, state):
    """Runs until the database connection fails. `state` survives a reconnection."""
    if not conn.execute("SELECT pg_try_advisory_lock(%s)", (LOCK,)).fetchone()[0]:
        raise SystemExit("Another collector is already running")
    store.create_schema(conn)
    last = store.last_poll(conn)
    if last:
        state.setdefault("feed", last[0])
        time.sleep(first_wait(last[1], datetime.now(UTC)))
    while True:
        # `asked` is set before the request, so a crash never shortens the interval.
        wait = max(state.get("not_before", 0) - time.monotonic(), 0)
        time.sleep(wait)
        feed, asked = next_feed(state.get("feed")), time.monotonic()
        state.update(feed=feed, not_before=asked + INTERVAL)
        worked, retry_after = poll(conn, feed, key)
        state["failures"] = 0 if worked else state.get("failures", 0) + 1
        state["not_before"] = asked + next_wait(state["failures"], retry_after)
        store.purge_raw(conn, datetime.now(UTC) - timedelta(days=keep_days))


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    url, key, keep_days, state = config.database_url(), config.api_key(), config.raw_keep_days(), {}
    while True:
        try:
            with psycopg.connect(url, autocommit=True, connect_timeout=10) as conn:
                run(conn, key, keep_days, state)
        except psycopg.OperationalError as error:
            log.error("Database unavailable (%s). Trying again in 10 seconds", type(error).__name__)
            time.sleep(10)


if __name__ == "__main__":
    main()
