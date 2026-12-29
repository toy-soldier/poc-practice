"""This module contains tests for the administrator commands and account logic."""

import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy.exc import IntegrityError
from sqlmodel import select

from app import accounts, admin, security
from app.models.user import User

BACKEND = Path(__file__).resolve().parents[1]
LRN = "123456789012"


def _login(client, username, password):
    return client.post("/auth/login", data={"username": username, "password": password})


def _refresh(client, refresh_token):
    return client.post("/auth/refresh", json={"refresh_token": refresh_token})


# --- Creating a user --------------------------------------------------------


def test_create_user_makes_an_account_with_a_temporary_password(db_session):
    temporary = accounts.create_user(db_session, "alice", LRN)

    user = db_session.exec(select(User)).one()
    assert (user.username, user.lrn) == ("alice", LRN)
    assert user.must_change_password is True
    assert user.is_active is True
    assert security.verify_password(temporary, user.password_hash)


def test_the_temporary_password_logs_in_but_forces_a_change(client, db_session):
    temporary = accounts.create_user(db_session, "alice")

    response = _login(client, "alice", temporary)

    assert response.status_code == 200
    assert response.json()["must_change_password"] is True
    token = response.json()["access_token"]
    me = client.get("/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 403


def test_a_user_may_have_no_lrn(db_session):
    accounts.create_user(db_session, "teacher1")
    accounts.create_user(db_session, "teacher2")  # two users without an LRN

    assert len(db_session.exec(select(User)).all()) == 2


# `ids` gives each case a readable name in the results.
@pytest.mark.parametrize(
    "lrn",
    [
        "12345678901",
        "1234567890123",
        "12345678901a",
        " 123456789012",
        "123456789012\n",
        "１２３４５６７８９０１２",
        "",
    ],
    ids=[
        "11-digits",
        "13-digits",
        "a-letter",
        "leading-space",
        "trailing-newline",
        "fullwidth-digits",
        "empty",
    ],
)
def test_create_user_rejects_a_bad_lrn(db_session, lrn):
    # The message must be ours: the database would refuse a bad LRN as well.
    with pytest.raises(accounts.AccountError, match="exactly 12 digits"):
        accounts.create_user(db_session, "alice", lrn)

    assert db_session.exec(select(User)).all() == []


@pytest.mark.parametrize(
    "username",
    ["al", "a" * 51, " alice", "alice "],
    ids=["too-short", "too-long", "leading-space", "trailing-space"],
)
def test_create_user_rejects_a_bad_username(db_session, username):
    with pytest.raises(accounts.AccountError, match="username"):
        accounts.create_user(db_session, username)


def test_create_user_rejects_a_duplicate_username(db_session):
    accounts.create_user(db_session, "alice")

    with pytest.raises(accounts.AccountError, match="already taken"):
        accounts.create_user(db_session, "alice")


def test_create_user_rejects_a_duplicate_lrn(db_session):
    accounts.create_user(db_session, "alice", LRN)

    with pytest.raises(accounts.AccountError, match="already belongs"):
        accounts.create_user(db_session, "bobby", LRN)

    assert len(db_session.exec(select(User)).all()) == 1


def test_the_database_itself_rejects_a_bad_lrn(db_session):
    # Written directly, so the checks in create_user are bypassed.
    db_session.add(User(username="alice", lrn="not-an-lrn"))

    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_temporary_passwords_are_random_and_easy_to_read():
    first = accounts.generate_temporary_password()
    second = accounts.generate_temporary_password()

    assert first != second
    assert len(first) == 12
    # Over many passwords, no character that looks like another one may appear.
    many = "".join(accounts.generate_temporary_password() for _ in range(300))
    assert not set(many) & set("0O1lI")


# --- Resetting a password ---------------------------------------------------


def test_reset_password_replaces_the_password_and_forces_a_change(client, db_session):
    old = accounts.create_user(db_session, "alice")

    new = accounts.reset_password(db_session, "alice")

    assert new != old
    assert _login(client, "alice", old).status_code == 401
    response = _login(client, "alice", new)
    assert response.status_code == 200
    assert response.json()["must_change_password"] is True


def test_reset_password_forces_a_change_even_after_the_user_chose_one(
    client, db_session
):
    temporary = accounts.create_user(db_session, "alice")
    token = _login(client, "alice", temporary).json()["access_token"]
    client.post(
        "/auth/change-password",
        json={"current_password": temporary, "new_password": "my-own-password"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert (
        _login(client, "alice", "my-own-password").json()["must_change_password"]
        is False
    )

    new = accounts.reset_password(db_session, "alice")

    assert _login(client, "alice", "my-own-password").status_code == 401
    assert _login(client, "alice", new).json()["must_change_password"] is True


def test_reset_password_signs_the_user_out_everywhere(client, db_session):
    temporary = accounts.create_user(db_session, "alice")
    this_device = _login(client, "alice", temporary).json()["refresh_token"]
    other_device = _login(client, "alice", temporary).json()["refresh_token"]

    accounts.reset_password(db_session, "alice")

    assert _refresh(client, this_device).status_code == 401
    assert _refresh(client, other_device).status_code == 401


def test_reset_password_leaves_other_users_alone(client, db_session):
    accounts.create_user(db_session, "alice")
    bobs_password = accounts.create_user(db_session, "bob")
    bobs_token = _login(client, "bob", bobs_password).json()["refresh_token"]

    accounts.reset_password(db_session, "alice")

    assert _refresh(client, bobs_token).status_code == 200
    assert _login(client, "bob", bobs_password).status_code == 200


def test_reset_password_for_an_unknown_user(db_session):
    with pytest.raises(accounts.AccountError, match="nobody"):
        accounts.reset_password(db_session, "nobody")


# --- The command line -------------------------------------------------------


def test_the_command_creates_a_user_and_prints_the_temporary_password(
    db_session, capsys
):
    assert admin.main(["create-user", "alice", "--lrn", LRN]) == 0

    output = capsys.readouterr().out
    user = db_session.exec(select(User)).one()
    assert user.lrn == LRN
    printed = output.split("(shown once): ")[1].split()[0]
    assert security.verify_password(printed, user.password_hash)


def test_the_command_reports_a_refusal_without_a_traceback(db_session, capsys):
    assert admin.main(["create-user", "alice"]) == 0
    capsys.readouterr()

    assert admin.main(["create-user", "alice"]) == 1

    captured = capsys.readouterr()
    assert "already taken" in captured.err
    assert "Traceback" not in captured.err
    assert captured.out == ""  # no password is printed on a failure


def test_the_command_resets_a_password(db_session, capsys):
    admin.main(["create-user", "alice"])
    capsys.readouterr()

    assert admin.main(["reset-password", "alice"]) == 0

    assert "Temporary password" in capsys.readouterr().out


def test_the_command_refuses_an_unknown_user(db_session, capsys):
    assert admin.main(["reset-password", "nobody"]) == 1
    assert "no user named" in capsys.readouterr().err


def test_the_command_needs_a_command_name():
    with pytest.raises(SystemExit):  # argparse prints the usage and exits
        admin.main([])


def test_the_module_can_be_run_as_a_command(db_session):
    # A real subprocess, as an administrator would run it. The test database name
    # reaches it through the environment.
    result = subprocess.run(
        [sys.executable, "-m", "app.admin", "create-user", "alice"],
        cwd=BACKEND,
        capture_output=True,
        text=True,
        check=False,  # the test looks at the exit code itself
    )

    assert result.returncode == 0, result.stderr
    assert "Temporary password (shown once)" in result.stdout
