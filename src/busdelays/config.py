import os


def required(name):
    value = os.environ.get(name, "").strip()
    if not value:
        raise SystemExit(f"Missing setting: {name}")
    return value


def database_url():
    return required("DATABASE_URL")


def api_key():
    return required("NTA_API_KEY")


def raw_keep_days():
    return int(os.environ.get("RAW_KEEP_DAYS", "3"))
