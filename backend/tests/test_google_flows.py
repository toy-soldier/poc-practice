"""Tests for the Google endpoints. Google itself is replaced by a fake."""

from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.responses import RedirectResponse
from sqlmodel import select

from app import accounts, config, google
from app.models.user import User

ALICE = google.Identity("sub-alice", "alice@example.com", True)


class FakeGoogle:
    """Stands in for the two functions of app/google.py."""

    def __init__(self):
        self.identity = ALICE  # who "signs in" next; None means it fails
        self.redirect_uris = []

    async def start(self, request, redirect_uri):
        self.redirect_uris.append(redirect_uri)
        return RedirectResponse("https://google.test/authorize", status_code=302)

    async def finish(self, request):
        if self.identity is None:
            raise google.GoogleError("refused")
        return self.identity


@pytest.fixture
def fake(monkeypatch):
    """Turn Google login on, with the fake in place of Google."""
    fake = FakeGoogle()
    monkeypatch.setattr(config, "GOOGLE_LOGIN_ENABLED", True)
    monkeypatch.setattr(google, "start", fake.start)
    monkeypatch.setattr(google, "finish", fake.finish)
    return fake


def _user(db_session, username="alice", **changes):
    """A user who has already replaced the temporary password."""
    accounts.create_user(db_session, username)
    user = db_session.exec(select(User).where(User.username == username)).one()
    user.must_change_password = False
    for name, value in changes.items():
        setattr(user, name, value)
    db_session.commit()
    return user


def _bearer(db_session, user):
    tokens = accounts.issue_tokens(db_session, user)
    return {"Authorization": f"Bearer {tokens.access_token}"}


def _get(client, path):
    """Visit a URL as a browser would, but stop at the first redirect."""
    return client.get(path, follow_redirects=False)


def _result(response):
    """The query parameters of a redirect to the frontend."""
    assert response.status_code == 302
    location = response.headers["location"]
    assert location.startswith(f"{config.PUBLIC_FRONTEND_URL}/?"), location
    return {name: v[0] for name, v in parse_qs(urlsplit(location).query).items()}


def _start_link(client, headers):
    ticket = client.post("/auth/google/link-ticket", headers=headers).json()["ticket"]
    response = _get(client, f"/auth/google/link?ticket={ticket}")
    assert response.headers["location"] == "https://google.test/authorize"
    return ticket


def _link(client, headers):
    _start_link(client, headers)
    return _result(_get(client, "/auth/google/callback"))


def _sign_in(client):
    _get(client, "/auth/google/login")
    return _result(_get(client, "/auth/google/callback"))


def _exchange(client, code):
    return client.post("/auth/google/exchange", json={"code": code})


# --- Google login switched off ------------------------------------------------


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("post", "/auth/google/link-ticket"),
        ("get", "/auth/google/link?ticket=x"),
        ("get", "/auth/google/login"),
        ("get", "/auth/google/callback"),
        ("post", "/auth/google/exchange"),
        ("get", "/auth/google"),
        ("delete", "/auth/google"),
    ],
)
def test_the_endpoints_do_not_exist_when_google_is_off(
    client, monkeypatch, method, path
):
    monkeypatch.setattr(config, "GOOGLE_LOGIN_ENABLED", False)
    assert client.request(method, path).status_code == 404


@pytest.mark.parametrize("on", [True, False])
def test_config_tells_the_frontend_whether_google_is_on(client, monkeypatch, on):
    monkeypatch.setattr(config, "GOOGLE_LOGIN_ENABLED", on)
    assert client.get("/auth/google/config").json() == {"enabled": on}


# --- Linking --------------------------------------------------------------------


def test_linking_stores_the_google_account(client, db_session, fake):
    alice = _user(db_session)
    headers = _bearer(db_session, alice)

    assert _link(client, headers) == {"google_result": "linked"}

    assert client.get("/auth/google", headers=headers).json() == {
        "linked": True,
        "email": "alice@example.com",
    }
    assert fake.redirect_uris == [f"{config.PUBLIC_API_URL}/auth/google/callback"]


def test_an_unverified_email_is_not_stored(client, db_session, fake):
    alice = _user(db_session)
    fake.identity = google.Identity("sub-alice", "someone@example.com", False)

    _link(client, _bearer(db_session, alice))

    assert accounts.get_google_identity(db_session, alice.id).email is None


def test_a_link_ticket_needs_a_login_and_a_changed_password(client, db_session, fake):
    assert client.post("/auth/google/link-ticket").status_code == 401
    new_user = _user(db_session, must_change_password=True)
    response = client.post(
        "/auth/google/link-ticket", headers=_bearer(db_session, new_user)
    )
    assert response.status_code == 403


def test_a_link_ticket_works_once(client, db_session, fake):
    ticket = _start_link(client, _bearer(db_session, _user(db_session)))

    response = _get(client, f"/auth/google/link?ticket={ticket}")

    assert _result(response) == {"google_error": "bad_ticket"}


def test_a_login_code_is_not_a_link_ticket(client, db_session, fake):
    code = accounts.create_one_time_code(db_session, _user(db_session).id, "login")

    response = _get(client, f"/auth/google/link?ticket={code}")

    assert _result(response) == {"google_error": "bad_ticket"}


def test_a_google_account_of_another_user_is_refused(client, db_session, fake):
    bob = _user(db_session, "bobby")
    accounts.link_google(db_session, bob.id, ALICE.sub, None)
    alice = _user(db_session)

    result = _link(client, _bearer(db_session, alice))

    assert result == {"google_error": "account_in_use"}
    assert accounts.get_google_identity(db_session, alice.id) is None


def test_a_second_google_account_is_refused(client, db_session, fake):
    alice = _user(db_session)
    accounts.link_google(db_session, alice.id, "sub-old", None)

    result = _link(client, _bearer(db_session, alice))

    assert result == {"google_error": "already_linked"}


@pytest.mark.parametrize(
    "change", [{"is_active": False}, {"must_change_password": True}]
)
def test_a_user_who_changed_while_at_google_is_not_linked(
    client, db_session, fake, change
):
    alice = _user(db_session)
    _start_link(client, _bearer(db_session, alice))
    for name, value in change.items():
        setattr(alice, name, value)
    db_session.commit()

    result = _result(_get(client, "/auth/google/callback"))

    assert result == {"google_error": "link_failed"}
    assert accounts.get_google_identity(db_session, alice.id) is None


# --- Signing in -------------------------------------------------------------------


def test_signing_in_with_a_linked_account(client, db_session, fake):
    alice = _user(db_session)
    accounts.link_google(db_session, alice.id, ALICE.sub, None)

    code = _sign_in(client)["google_code"]
    response = _exchange(client, code)

    assert response.status_code == 200
    body = response.json()
    assert body["must_change_password"] is False
    me = client.get("/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.json()["username"] == "alice"
    refreshed = client.post(
        "/auth/refresh", json={"refresh_token": body["refresh_token"]}
    )
    assert refreshed.status_code == 200
    assert _exchange(client, code).status_code == 401  # a code works once


def test_the_email_is_never_used_to_find_the_user(client, db_session, fake):
    alice = _user(db_session)
    accounts.link_google(db_session, alice.id, "another-sub", ALICE.email)

    assert _sign_in(client) == {"google_error": "not_linked"}


def test_an_unlinked_google_account_creates_nothing(client, db_session, fake):
    assert _sign_in(client) == {"google_error": "not_linked"}
    assert db_session.exec(select(User)).all() == []


def test_a_disabled_user_looks_like_an_unlinked_one(client, db_session, fake):
    alice = _user(db_session, is_active=False)
    accounts.link_google(db_session, alice.id, ALICE.sub, None)

    assert _sign_in(client) == {"google_error": "not_linked"}


def test_a_user_disabled_before_the_exchange_gets_no_tokens(client, db_session, fake):
    alice = _user(db_session)
    accounts.link_google(db_session, alice.id, ALICE.sub, None)
    code = _sign_in(client)["google_code"]
    alice.is_active = False
    db_session.commit()

    assert _exchange(client, code).status_code == 401


def test_a_link_ticket_cannot_be_exchanged_for_tokens(client, db_session, fake):
    ticket = accounts.create_one_time_code(db_session, _user(db_session).id, "link")
    assert _exchange(client, ticket).status_code == 401


# --- Failures -----------------------------------------------------------------------


def test_a_failure_at_google_is_reported(client, fake):
    fake.identity = None
    assert _sign_in(client) == {"google_error": "google_failed"}


def test_a_callback_that_nobody_started_is_refused(client, db_session, fake):
    alice = _user(db_session)
    accounts.link_google(db_session, alice.id, ALICE.sub, None)

    response = _get(client, "/auth/google/callback")

    assert _result(response) == {"google_error": "google_failed"}


def test_a_callback_cannot_be_repeated(client, db_session, fake):
    alice = _user(db_session)
    accounts.link_google(db_session, alice.id, ALICE.sub, None)
    _sign_in(client)

    response = _get(client, "/auth/google/callback")

    assert _result(response) == {"google_error": "google_failed"}


# --- Unlinking ----------------------------------------------------------------------


def test_unlinking_stops_google_sign_in_and_ends_sessions(client, db_session, fake):
    alice = _user(db_session)
    accounts.link_google(db_session, alice.id, ALICE.sub, None)
    tokens = _exchange(client, _sign_in(client)["google_code"]).json()
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}

    assert client.delete("/auth/google", headers=headers).status_code == 204

    assert _sign_in(client) == {"google_error": "not_linked"}
    refreshed = client.post(
        "/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
    )
    assert refreshed.status_code == 401
