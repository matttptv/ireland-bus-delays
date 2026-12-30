import requests

BASE_URL = "https://api.nationaltransport.ie/gtfsr/v2"


class FeedError(Exception):
    """A failed request. The message never contains the key."""

    def __init__(self, message, status=None, retry_after=None):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after


def fetch(feed, key):
    try:
        response = requests.get(
            f"{BASE_URL}/{feed}", params={"format": "json"}, headers={"x-api-key": key}, timeout=(10, 30)
        )
    except requests.RequestException as error:
        raise FeedError(type(error).__name__) from None
    if response.status_code != 200:
        wait = response.headers.get("Retry-After", "")
        raise FeedError(f"HTTP {response.status_code}", response.status_code, int(wait) if wait.isdigit() else None)
    return response.content
