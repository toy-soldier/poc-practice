"""This module contains tests for the register, login and refresh endpoints."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlmodel import select

from app import security
from app.models.refresh_token import RefreshToken
from app.models.user import User

PASSWORD = "correct-horse"


def _make_user(db_session, username="alice", password=PASSWORD, **fields):
    password_hash = security.hash_password(password) if password else None
    user = User(username=username, password_hash=password_hash, **fields)
    db_session.add(user)
    db_session.commit()
    return user


def _login(client, username="alice", password=PASSWORD):
    # The login endpoint takes form data (OAuth2PasswordRequestForm), not JSON.
    return client.post("/auth/login", data={"username": username, "password": password})


# --- Register --------------------------------------------------------------


def test_register_creates_a_user(client, db_session):
    response = client.post(
        "/auth/register", json={"username": "alice", "password": PASSWORD}
    )

    assert response.status_code == 201
    body = response.json()
    assert body["username"] == "alice"
    assert body["must_change_password"] is False
    assert "password" not in body
    assert "password_hash" not in body

    stored = db_session.exec(select(User)).one()
    assert stored.password_hash.startswith("$argon2id$")
    assert PASSWORD not in stored.password_hash


def test_register_rejects_a_duplicate_username(client):
    payload = {"username": "alice", "password": PASSWORD}
    assert client.post("/auth/register", json=payload).status_code == 201
    assert client.post("/auth/register", json=payload).status_code == 409


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param({"username": "alice", "password": "short"}, id="short-password"),
        pytest.param({"username": "al", "password": PASSWORD}, id="short-username"),
        pytest.param({"username": "alice"}, id="no-password"),
    ],
)
def test_register_rejects_invalid_input(client, payload):
    assert client.post("/auth/register", json=payload).status_code == 422


# --- Login -----------------------------------------------------------------


def test_login_returns_tokens(client, db_session):
    user = _make_user(db_session)

    response = _login(client)

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert security.decode_access_token(body["access_token"]) == user.id
    assert body["refresh_token"]


def test_login_stores_only_the_hash_of_the_refresh_token(client, db_session):
    user = _make_user(db_session)

    refresh_token = _login(client).json()["refresh_token"]

    stored = db_session.exec(select(RefreshToken)).one()
    assert stored.user_id == user.id
    assert stored.token_hash == security.hash_refresh_token(refresh_token)
    assert stored.token_hash != refresh_token
    assert stored.revoked is False


def test_login_reports_must_change_password(client, db_session):
    _make_user(db_session, must_change_password=True)
    assert _login(client).json()["must_change_password"] is True


def test_login_failures_all_look_the_same(client, db_session):
    _make_user(db_session, username="alice")
    _make_user(db_session, username="bob", is_active=False)
    _make_user(db_session, username="carol", password=None)

    responses = [
        _login(client, "alice", "wrong-password"),  # wrong password
        _login(client, "nobody", PASSWORD),  # unknown user
        _login(client, "bob", PASSWORD),  # inactive user
        _login(client, "carol", PASSWORD),  # user with no password set
    ]

    for response in responses:
        assert response.status_code == 401

    distinct_bodies = {response.text for response in responses}
    assert len(distinct_bodies) == 1, f"responses differ: {distinct_bodies}"


def test_failed_login_creates_no_refresh_token(client, db_session):
    _make_user(db_session)
    _login(client, "alice", "wrong-password")
    assert db_session.exec(select(RefreshToken)).all() == []


def test_login_with_json_is_rejected(client, db_session):
    _make_user(db_session)
    response = client.post(
        "/auth/login", json={"username": "alice", "password": PASSWORD}
    )
    assert response.status_code == 422


# --- Refresh ---------------------------------------------------------------


def test_refresh_returns_a_new_access_token(client, db_session):
    user = _make_user(db_session)
    refresh_token = _login(client).json()["refresh_token"]

    response = client.post("/auth/refresh", json={"refresh_token": refresh_token})

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert security.decode_access_token(body["access_token"]) == user.id


def _refresh_rejected(client, refresh_token):
    response = client.post("/auth/refresh", json={"refresh_token": refresh_token})
    assert response.status_code == 401
    return response.text


def _stored_token(db_session, username):
    """The refresh token row of the given user."""
    return db_session.exec(
        select(RefreshToken).join(User).where(User.username == username)
    ).one()


def test_refresh_failures_all_look_the_same(client, db_session):
    for username in ("alice", "bob", "carol"):
        _make_user(db_session, username=username)
    revoked = _login(client, "alice").json()["refresh_token"]
    expired = _login(client, "bob").json()["refresh_token"]
    deactivated = _login(client, "carol").json()["refresh_token"]

    _stored_token(db_session, "alice").revoked = True
    _stored_token(db_session, "bob").expires_at = datetime.now(UTC) - timedelta(
        minutes=1
    )
    # carol is suddenly deactivated
    db_session.exec(
        select(User).where(User.username == "carol")
    ).one().is_active = False
    db_session.commit()

    distinct_bodies = {
        _refresh_rejected(client, "never-issued"),  # unknown token
        _refresh_rejected(client, revoked),
        _refresh_rejected(client, expired),
        _refresh_rejected(client, deactivated),
    }
    assert len(distinct_bodies) == 1, f"responses differ: {distinct_bodies}"
