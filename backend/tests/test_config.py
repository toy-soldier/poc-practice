"""This module contains tests for the backend's configuration."""

import importlib.util

import pytest

from app import config

REQUIRED = ["POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DBNAME", "JWT_SECRET"]


def _get_fresh_config_for_testing(monkeypatch):
    # Run a fresh copy of config.py under another name, so the cached
    # `app.config` module that the other tests use is left untouched.
    spec = importlib.util.spec_from_file_location("config_under_test", config.__file__)
    module = importlib.util.module_from_spec(spec)

    # config.py calls load_dotenv(), which would refill the variable from .env so disable it.
    # (`lambda: None` is a tiny do-nothing function, used as a stand-in.)
    monkeypatch.setattr("dotenv.load_dotenv", lambda: None)
    return spec, module


# `parametrize` runs the test once for each name in REQUIRED. `monkeypatch` is a
# pytest helper: whatever it changes is put back when the test ends.
@pytest.mark.parametrize("name", REQUIRED)
def test_config_requires_variable(name, monkeypatch):
    spec, module = _get_fresh_config_for_testing(monkeypatch)

    # Variable is missing.
    monkeypatch.delenv(name)
    with pytest.raises(RuntimeError, match=name):
        spec.loader.exec_module(module)

    # Variable is blank.
    monkeypatch.setenv(name, "")
    with pytest.raises(RuntimeError, match=name):
        spec.loader.exec_module(module)


def _set_google_config(
    monkeypatch, client_id=None, client_secret=None, session_secret=None
):
    spec, module = _get_fresh_config_for_testing(monkeypatch)

    settings = {
        "GOOGLE_CLIENT_ID": client_id,
        "GOOGLE_CLIENT_SECRET": client_secret,
        "SESSION_SECRET": session_secret,
    }
    for name, value in settings.items():
        if value is None:
            monkeypatch.delenv(name, raising=False)
        else:
            monkeypatch.setenv(name, value)
    spec.loader.exec_module(module)
    return module


def test_google_login_is_off_without_google_settings_and_no_session_secret(monkeypatch):
    assert _set_google_config(monkeypatch).GOOGLE_LOGIN_ENABLED is False


def test_google_login_is_off_without_google_settings_but_with_session_secret(
    monkeypatch,
):
    assert (
        _set_google_config(
            monkeypatch, session_secret="a-session-secret"
        ).GOOGLE_LOGIN_ENABLED
        is False
    )


def test_google_login_is_on_with_both_google_settings_and_session_secret(monkeypatch):
    assert (
        _set_google_config(
            monkeypatch, "an-id", "a-secret", session_secret="a-session-secret"
        ).GOOGLE_LOGIN_ENABLED
        is True
    )


@pytest.mark.parametrize(
    ("client_id", "client_secret", "session_secret"),
    [
        ("an-id", None, None),
        (None, "a-secret", None),
        ("", "a-secret", None),
        ("an-id", "", None),
        ("an-id", None, "xyz"),
        (None, "a-secret", "xyz"),
        ("", "a-secret", "xyz"),
        ("an-id", "", "xyz"),
    ],
    ids=[
        "only-the-id",
        "only-the-secret",
        "blank-id",
        "blank-secret",
        "only-the-id-and-session",
        "only-the-secret-and-session",
        "blank-id-and-session",
        "blank-secret-and-session",
    ],
)
def test_one_google_setting_alone_is_refused(
    monkeypatch, client_id, client_secret, session_secret
):
    with pytest.raises(RuntimeError, match="set together"):
        _set_google_config(monkeypatch, client_id, client_secret, session_secret)


@pytest.mark.parametrize("session_secret", [None, ""], ids=["missing", "blank"])
def test_google_login_without_a_session_secret_is_refused(monkeypatch, session_secret):
    with pytest.raises(RuntimeError, match="SESSION_SECRET"):
        _set_google_config(monkeypatch, "an-id", "a-secret", session_secret)
