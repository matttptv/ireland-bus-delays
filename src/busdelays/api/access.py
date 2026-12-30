"""Who is asking, and how much they may ask."""
import hashlib
from typing import Annotated

import redis
from fastapi import Cookie, Depends, Header, HTTPException, Request, Response

ANONYMOUS_PER_MINUTE = 60
KEY_PER_MINUTE = 300
COOKIE = "session"


def digest(secret):
    """Enough for long random secrets. Passwords use Argon2 instead."""
    return hashlib.sha256(secret.encode()).digest()


def connection(request: Request):
    with request.app.state.pool.connection() as conn:
        yield conn


Database = Annotated[object, Depends(connection)]


def limit(request, response, name, maximum, seconds, needed=False):
    """Stops with 429 above the maximum. If Redis is down, only `needed` limits stop the request."""
    try:
        used, left = request.app.state.store.count(name, seconds)
    except redis.RedisError:
        if needed:
            raise HTTPException(503, "Try again in a few minutes") from None
        return
    if response is not None:
        response.headers["RateLimit-Limit"] = str(maximum)
        response.headers["RateLimit-Remaining"] = str(max(maximum - used, 0))
        response.headers["RateLimit-Reset"] = str(left)
    if used > maximum:
        raise HTTPException(429, "Too many requests", {"Retry-After": str(max(left, 1))})


def client(request):
    return request.client.host if request.client else "unknown"


def public(request: Request, response: Response, conn: Database, x_api_key: Annotated[str | None, Header()] = None):
    if x_api_key is None:
        return limit(request, response, f"ip:{client(request)}", ANONYMOUS_PER_MINUTE, 60)
    limit(request, None, f"key-try:{client(request)}", KEY_PER_MINUTE * 2, 60)  # guessing keys
    found = conn.execute("SELECT key_id FROM app.api_key WHERE key_hash = %s", (digest(x_api_key),)).fetchone()
    if not found:
        raise HTTPException(401, "Unknown API key")
    limit(request, response, f"key:{found[0]}", KEY_PER_MINUTE, 60)


def same_site(request: Request):
    """Browsers send Origin on writes. Another site must not act with the visitor's cookie."""
    origin = request.headers.get("origin")
    if origin is not None and origin not in request.app.state.origins:
        raise HTTPException(403, "Request from another site")


def account(conn: Database, session: Annotated[str | None, Cookie()] = None):
    found = session and conn.execute(
        """SELECT account_id, email FROM app.session JOIN app.account USING (account_id)
           WHERE token_hash = %s AND expires_at > now()""", (digest(session),)).fetchone()
    if not found:
        raise HTTPException(401, "Sign in first")
    return {"id": found[0], "email": found[1]}


Account = Annotated[dict, Depends(account)]
