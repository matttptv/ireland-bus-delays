"""Accounts, favourite routes and API keys."""
import secrets
from typing import Annotated

import psycopg
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response

from . import models
from .access import COOKIE, Account, Database, client, digest, limit, same_site
from .public import rows

router = APIRouter(prefix="/api/v1", tags=["account"], dependencies=[Depends(same_site)])
hasher = PasswordHasher()
NOBODY = hasher.hash(secrets.token_hex(16))  # checked for unknown emails, so both answers take the same time
SESSION_DAYS, MAX_KEYS = 30, 5


def start_session(request, response, conn, account_id):
    token = secrets.token_urlsafe(32)
    conn.execute("DELETE FROM app.session WHERE account_id = %s AND expires_at < now()", (account_id,))
    conn.execute("INSERT INTO app.session VALUES (%s, %s, now() + make_interval(days => %s))",
                 (digest(token), account_id, SESSION_DAYS))
    response.set_cookie(COOKIE, token, max_age=SESSION_DAYS * 86400, httponly=True, samesite="lax",
                        secure=request.app.state.secure_cookie, path="/api")


def forget_cookie(request, response):
    response.delete_cookie(COOKIE, path="/api", httponly=True, samesite="lax", secure=request.app.state.secure_cookie)


def matches(password_hash, password):
    try:
        return hasher.verify(password_hash, password)
    except VerificationError:
        return False


@router.post("/account", status_code=201, response_model=models.AccountInfo)
def create_account(request: Request, response: Response, conn: Database, body: models.Credentials):
    limit(request, None, f"signup:{client(request)}", 10, 3600, needed=True)
    email = body.email.lower()
    try:
        with conn.transaction():
            account_id = conn.execute("INSERT INTO app.account (email, password_hash) VALUES (%s, %s) RETURNING account_id",
                                      (email, hasher.hash(body.password))).fetchone()[0]
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, "This email already has an account") from None
    start_session(request, response, conn, account_id)
    return {"email": email}


@router.post("/session", response_model=models.AccountInfo)
def sign_in(request: Request, response: Response, conn: Database, body: models.Credentials):
    email = body.email.lower()
    attempts = f"login:{client(request)}:{email}"
    limit(request, None, f"login:{client(request)}", 50, 900, needed=True)
    limit(request, None, attempts, 10, 900, needed=True)
    found = conn.execute("SELECT account_id, password_hash FROM app.account WHERE email = %s", (email,)).fetchone()
    if not matches(found[1] if found else NOBODY, body.password) or not found:
        raise HTTPException(401, "Wrong email or password")
    request.app.state.store.reset(attempts)
    start_session(request, response, conn, found[0])
    return {"email": email}


@router.delete("/session", status_code=204)
def sign_out(request: Request, response: Response, conn: Database, session: Annotated[str | None, Cookie()] = None):
    if session:
        conn.execute("DELETE FROM app.session WHERE token_hash = %s", (digest(session),))
    forget_cookie(request, response)


@router.get("/account", response_model=models.AccountInfo)
def get_account(account: Account):
    return account


@router.delete("/account", status_code=204)
def delete_account(request: Request, response: Response, conn: Database, account: Account, body: models.Password):
    """Removes the account, favourites and keys for good."""
    limit(request, None, f"delete:{account['id']}", 10, 900, needed=True)
    saved = conn.execute("SELECT password_hash FROM app.account WHERE account_id = %s", (account["id"],)).fetchone()
    if not saved or not matches(saved[0], body.password):
        raise HTTPException(403, "Wrong password")
    conn.execute("DELETE FROM app.account WHERE account_id = %s", (account["id"],))
    forget_cookie(request, response)


@router.get("/favourites", response_model=list[models.RouteName])
def get_favourites(conn: Database, account: Account):
    return rows(conn, """SELECT route_id, short_name AS name, long_name AS between
                         FROM app.favourite JOIN ref.route USING (route_id)
                         WHERE account_id = %s ORDER BY length(short_name), short_name, route_id""", (account["id"],))


@router.put("/favourites/{route_id}", status_code=204)
def add_favourite(conn: Database, account: Account, route_id: str):
    added = conn.execute("""INSERT INTO app.favourite SELECT %s, route_id FROM ref.route WHERE route_id = %s
                            ON CONFLICT (account_id, route_id) DO UPDATE SET route_id = excluded.route_id""",
                         (account["id"], route_id))
    if not added.rowcount:
        raise HTTPException(404, "Route not found")


@router.delete("/favourites/{route_id}", status_code=204)
def remove_favourite(conn: Database, account: Account, route_id: str):
    conn.execute("DELETE FROM app.favourite WHERE account_id = %s AND route_id = %s", (account["id"], route_id))


@router.get("/keys", response_model=list[models.Key])
def get_keys(conn: Database, account: Account):
    return rows(conn, "SELECT key_id, name, hint, created_at FROM app.api_key WHERE account_id = %s ORDER BY key_id",
                (account["id"],))


@router.post("/keys", status_code=201, response_model=models.NewKey)
def create_key(conn: Database, account: Account, body: models.KeyName):
    key = "bus_" + secrets.token_urlsafe(32)
    with conn.transaction():
        # Locks the account, so two requests at once cannot pass the maximum.
        conn.execute("SELECT FROM app.account WHERE account_id = %s FOR UPDATE", (account["id"],))
        if len(get_keys(conn, account)) >= MAX_KEYS:
            raise HTTPException(409, f"Delete a key first. The maximum is {MAX_KEYS}")
        created = rows(conn, """INSERT INTO app.api_key (account_id, name, hint, key_hash) VALUES (%s, %s, %s, %s)
                                RETURNING key_id, name, hint, created_at""",
                       (account["id"], body.name, key[-4:], digest(key)))
    return {**created[0], "key": key}


@router.delete("/keys/{key_id}", status_code=204)
def delete_key(conn: Database, account: Account, key_id: int):
    if not conn.execute("DELETE FROM app.api_key WHERE account_id = %s AND key_id = %s",
                        (account["id"], key_id)).rowcount:
        raise HTTPException(404, "Key not found")
