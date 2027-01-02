"""This module contains tests for linking Google accounts and for one-time codes."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app import accounts
from app.models.oauth_identity import OAuthIdentity
from app.models.one_time_code import OneTimeCode
from app.models.refresh_token import RefreshToken
from app.models.user import User


def _user(db_session, username="alice"):
    accounts.create_user(db_session, username)
    return db_session.exec(select(User).where(User.username == username)).one()


def _refresh_token_for(db_session, user_id, token_hash):
    db_session.add(
        RefreshToken(
            user_id=user_id,
            token_hash=token_hash,
            expires_at=datetime.now(UTC) + timedelta(days=1),
        )
    )
    db_session.commit()


# --- Linking a Google account ------------------------------------------------


def test_a_linked_google_account_finds_its_user(db_session):
    user = _user(db_session)

    accounts.link_google(db_session, user.id, "google-sub-1", "alice@example.com")

    found = accounts.find_user_by_google(db_session, "google-sub-1")
    assert found.id == user.id
    identity = accounts.get_google_identity(db_session, user.id)
    assert (identity.subject, identity.email) == ("google-sub-1", "alice@example.com")
    assert identity.linked_at.tzinfo is not None


def test_an_unknown_google_account_finds_nobody(db_session):
    _user(db_session)
    assert accounts.find_user_by_google(db_session, "never-linked") is None


def test_a_google_account_cannot_be_linked_to_two_users(db_session):
    alice = _user(db_session, "alice")
    bobby = _user(db_session, "bobby")
    accounts.link_google(db_session, alice.id, "google-sub-1", None)

    with pytest.raises(accounts.GoogleAccountInUse):
        accounts.link_google(db_session, bobby.id, "google-sub-1", None)

    assert accounts.find_user_by_google(db_session, "google-sub-1").id == alice.id


def test_a_user_cannot_link_a_second_google_account(db_session):
    alice = _user(db_session)
    accounts.link_google(db_session, alice.id, "google-sub-1", None)

    with pytest.raises(accounts.GoogleAlreadyLinked):
        accounts.link_google(db_session, alice.id, "google-sub-2", None)

    assert accounts.find_user_by_google(db_session, "google-sub-2") is None


# `ids` gives each case a readable name in the results.
@pytest.mark.parametrize(
    ("first", "second"),
    [
        ((1, "same-sub"), (2, "same-sub")),
        ((1, "sub-a"), (1, "sub-b")),
    ],
    ids=["same-google-account-two-users", "same-user-two-google-accounts"],
)
def test_the_database_itself_enforces_both_rules(db_session, first, second):
    # Written directly, so the checks in link_google are bypassed. The users are
    # made first, so the foreign keys are satisfied.
    _user(db_session, "alice")
    _user(db_session, "bobby")
    for user_id, subject in (first, second):
        db_session.add(
            OAuthIdentity(
                user_id=user_id,
                provider="google",
                subject=subject,
                linked_at=datetime.now(UTC),
            )
        )
        if (user_id, subject) == first:
            db_session.commit()

    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


# --- Unlinking ----------------------------------------------------------------


def test_unlinking_removes_the_link_and_signs_the_user_out(db_session):
    alice = _user(db_session, "alice")
    bobby = _user(db_session, "bobby")
    accounts.link_google(db_session, alice.id, "google-sub-1", None)
    _refresh_token_for(db_session, alice.id, "alice-token")
    _refresh_token_for(db_session, bobby.id, "bobby-token")

    assert accounts.unlink_google(db_session, alice.id) is True

    assert accounts.find_user_by_google(db_session, "google-sub-1") is None
    tokens = {t.token_hash: t.revoked for t in db_session.exec(select(RefreshToken))}
    assert tokens == {"alice-token": True, "bobby-token": False}


def test_after_unlinking_another_google_account_can_be_linked(db_session):
    alice = _user(db_session)
    accounts.link_google(db_session, alice.id, "google-sub-1", None)
    accounts.unlink_google(db_session, alice.id)

    accounts.link_google(db_session, alice.id, "google-sub-2", None)

    assert accounts.find_user_by_google(db_session, "google-sub-2").id == alice.id


def test_unlinking_when_nothing_is_linked_changes_nothing(db_session):
    alice = _user(db_session)
    _refresh_token_for(db_session, alice.id, "alice-token")

    assert accounts.unlink_google(db_session, alice.id) is False

    assert db_session.exec(select(RefreshToken)).one().revoked is False


def test_reset_password_removes_only_that_users_google_link(db_session):
    alice = _user(db_session, "alice")
    bobby = _user(db_session, "bobby")
    accounts.link_google(db_session, alice.id, "google-sub-1", None)
    accounts.link_google(db_session, bobby.id, "google-sub-2", None)

    accounts.reset_password(db_session, "alice")

    assert accounts.find_user_by_google(db_session, "google-sub-1") is None
    assert accounts.find_user_by_google(db_session, "google-sub-2").id == bobby.id


# --- One-time codes -----------------------------------------------------------


def test_a_one_time_code_works_once(db_session):
    alice = _user(db_session)
    code = accounts.create_one_time_code(db_session, alice.id, "login")

    assert accounts.consume_one_time_code(db_session, code, "login") == alice.id
    assert accounts.consume_one_time_code(db_session, code, "login") is None


def test_a_used_code_stays_used_in_other_sessions(db_session, engine):
    # Each web request has its own session, so "used" must be saved, not just
    # remembered inside one session.
    alice = _user(db_session)
    code = accounts.create_one_time_code(db_session, alice.id, "login")

    with Session(engine) as other_session:
        assert accounts.consume_one_time_code(other_session, code, "login") == alice.id

    with Session(engine) as third_session:
        assert accounts.consume_one_time_code(third_session, code, "login") is None


def test_only_the_hash_of_a_code_is_stored(db_session):
    alice = _user(db_session)
    code = accounts.create_one_time_code(db_session, alice.id, "login")

    stored = db_session.exec(select(OneTimeCode)).one()
    assert stored.code_hash != code
    assert len(stored.code_hash) == 64


def test_codes_are_different_each_time(db_session):
    alice = _user(db_session)
    first = accounts.create_one_time_code(db_session, alice.id, "login")
    second = accounts.create_one_time_code(db_session, alice.id, "login")
    assert first != second


def test_a_code_works_only_for_its_own_purpose(db_session):
    alice = _user(db_session)
    code = accounts.create_one_time_code(db_session, alice.id, "link")

    assert accounts.consume_one_time_code(db_session, code, "login") is None
    # The refused attempt must not have used the code up.
    assert accounts.consume_one_time_code(db_session, code, "link") == alice.id


def test_an_expired_code_is_refused(db_session):
    alice = _user(db_session)
    code = accounts.create_one_time_code(db_session, alice.id, "login")
    stored = db_session.exec(select(OneTimeCode)).one()
    stored.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    db_session.commit()

    assert accounts.consume_one_time_code(db_session, code, "login") is None


def test_an_unknown_code_is_refused(db_session):
    assert accounts.consume_one_time_code(db_session, "never-issued", "login") is None
