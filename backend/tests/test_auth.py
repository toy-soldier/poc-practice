"""This module contains tests for the auth endpoints."""

from datetime import UTC, datetime, timedelta

import jwt
import pytest
from sqlmodel import select

from app import security
from app.config import JWT_ALGORITHM, JWT_SECRET
from app.models.refresh_token import RefreshToken
from app.models.user import User

# The fixtures `client` and `db_session` used below are defined in conftest.py.
PASSWORD = "correct-horse"


# Helpers start with an underscore: they are not tests.
def _make_user(
    db_session,
    username="alice",
    password=PASSWORD,
    must_change_password=False,
    **fields,
):
    password_hash = security.hash_password(password) if password else None
    user = User(
        username=username,
        password_hash=password_hash,
        must_change_password=must_change_password,
        **fields,
    )
    db_session.add(user)
    db_session.commit()
    return user


def _login(client, username="alice", password=PASSWORD):
    # The login endpoint takes form data (OAuth2PasswordRequestForm), not JSON.
    return client.post("/auth/login", data={"username": username, "password": password})


def _bearer(access_token):
    """The Authorization header that carries an access token."""
    return {"Authorization": f"Bearer {access_token}"}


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


# One test per payload. `id` is the name shown in the results.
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


# --- Logout ----------------------------------------------------------------


def _logout(client, refresh_token):
    return client.post("/auth/logout", json={"refresh_token": refresh_token})


def test_logout_revokes_the_refresh_token(client, db_session):
    _make_user(db_session)
    refresh_token = _login(client).json()["refresh_token"]

    response = _logout(client, refresh_token)

    assert response.status_code == 204
    assert response.content == b""
    assert _stored_token(db_session, "alice").revoked is True
    _refresh_rejected(client, refresh_token)  # it no longer works


def test_logout_leaves_other_sessions_alone(client, db_session):
    _make_user(db_session)
    this_device = _login(client).json()["refresh_token"]
    other_device = _login(client).json()["refresh_token"]

    _logout(client, this_device)

    response = client.post("/auth/refresh", json={"refresh_token": other_device})
    assert response.status_code == 200


def test_logout_is_harmless_when_repeated_or_for_an_unknown_token(client, db_session):
    _make_user(db_session)
    refresh_token = _login(client).json()["refresh_token"]

    assert _logout(client, refresh_token).status_code == 204
    assert _logout(client, refresh_token).status_code == 204  # already revoked
    assert _logout(client, "never-issued").status_code == 204


# --- Current user (/me) ----------------------------------------------------


def test_me_returns_the_logged_in_user(client, db_session):
    user = _make_user(db_session)
    access_token = _login(client).json()["access_token"]

    response = client.get("/me", headers=_bearer(access_token))

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == user.id
    assert body["username"] == "alice"
    assert "password_hash" not in body
    assert "is_active" not in body


def test_me_without_a_token_is_rejected(client):
    assert client.get("/me").status_code == 401


def test_me_failures_all_look_the_same(client, db_session):
    user = _make_user(db_session, username="alice")
    disabled = _make_user(db_session, username="bob")
    past = datetime.now(UTC) - timedelta(minutes=1)
    future = datetime.now(UTC) + timedelta(minutes=5)
    disabled_token = security.create_access_token(disabled.id)
    disabled.is_active = False
    db_session.commit()

    bad_tokens = [
        "not-a-token",  # garbage
        jwt.encode({"sub": str(user.id), "exp": past}, JWT_SECRET, JWT_ALGORITHM),
        jwt.encode(
            {"sub": str(user.id), "exp": future}, "another-key-" * 5, JWT_ALGORITHM
        ),  # signed with another key
        security.create_access_token(999_999),  # user does not exist
        disabled_token,  # user was disabled
    ]

    responses = [client.get("/me", headers=_bearer(token)) for token in bad_tokens]

    for response in responses:
        assert response.status_code == 401
    distinct_bodies = {response.text for response in responses}
    assert len(distinct_bodies) == 1, f"responses differ: {distinct_bodies}"


# --- Forced password change -------------------------------------------------

NEW_PASSWORD = "a-brand-new-password"


def _change_password(client, access_token, current=PASSWORD, new=NEW_PASSWORD):
    return client.post(
        "/auth/change-password",
        json={"current_password": current, "new_password": new},
        headers=_bearer(access_token),
    )


def test_user_who_must_change_password_is_blocked_everywhere_else(client, db_session):
    _make_user(db_session, must_change_password=True)
    access_token = _login(client).json()["access_token"]

    response = client.get("/me", headers=_bearer(access_token))

    assert response.status_code == 403
    assert response.json()["detail"] == "Password change required"


def test_changing_the_password_lifts_the_restriction(client, db_session):
    user = _make_user(db_session, must_change_password=True)
    access_token = _login(client).json()["access_token"]
    old_hash = user.password_hash

    response = _change_password(client, access_token)

    assert response.status_code == 200
    assert "log in again" in response.json()["message"]
    # Reload the row: the endpoint changed it through a different session.
    db_session.refresh(user)
    assert user.must_change_password is False
    assert user.password_hash != old_hash

    assert _login(client, password=PASSWORD).status_code == 401  # old password
    new_login = _login(client, password=NEW_PASSWORD)
    assert new_login.status_code == 200
    assert new_login.json()["must_change_password"] is False
    me = client.get("/me", headers=_bearer(new_login.json()["access_token"]))
    assert me.status_code == 200


def test_wrong_current_password_changes_nothing(client, db_session):
    user = _make_user(db_session, must_change_password=True)
    access_token = _login(client).json()["access_token"]
    old_hash = user.password_hash

    response = _change_password(client, access_token, current="not-my-password")

    assert response.status_code == 400
    db_session.refresh(user)
    assert user.must_change_password is True
    assert user.password_hash == old_hash


def test_new_password_must_differ_from_the_current_one(client, db_session):
    user = _make_user(db_session, must_change_password=True)
    access_token = _login(client).json()["access_token"]

    response = _change_password(client, access_token, new=PASSWORD)

    assert response.status_code == 400
    db_session.refresh(user)
    assert user.must_change_password is True  # still has to change it


def test_new_password_must_be_long_enough(client, db_session):
    _make_user(db_session, must_change_password=True)
    access_token = _login(client).json()["access_token"]
    assert _change_password(client, access_token, new="short").status_code == 422


def test_changing_the_password_signs_out_every_device(client, db_session):
    _make_user(db_session)
    this_device = _login(client).json()
    other_device = _login(client).json()

    _change_password(client, this_device["access_token"])

    _refresh_rejected(client, this_device["refresh_token"])
    _refresh_rejected(client, other_device["refresh_token"])


def test_a_user_who_does_not_have_to_change_can_still_change_their_password(
    client, db_session
):
    _make_user(db_session, must_change_password=False)
    access_token = _login(client).json()["access_token"]
    assert _change_password(client, access_token).status_code == 200
    assert _login(client, password=NEW_PASSWORD).status_code == 200


def test_changing_the_password_needs_a_token(client):
    response = client.post(
        "/auth/change-password",
        json={"current_password": PASSWORD, "new_password": NEW_PASSWORD},
    )
    assert response.status_code == 401
