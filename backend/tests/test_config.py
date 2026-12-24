"""This module contains tests for the backend's configuration."""

import importlib.util

import pytest

from app import config

REQUIRED = ["POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DBNAME", "JWT_SECRET"]


# `parametrize` runs the test once for each name in REQUIRED. `monkeypatch` is a
# pytest helper: whatever it changes is put back when the test ends.
@pytest.mark.parametrize("name", REQUIRED)
def test_config_requires_variable(name, monkeypatch):
    # Run a fresh copy of config.py under another name, so the cached
    # `app.config` module that the other tests use is left untouched.
    spec = importlib.util.spec_from_file_location("config_under_test", config.__file__)
    module = importlib.util.module_from_spec(spec)

    # config.py calls load_dotenv(), which would refill the variable from .env so disable it.
    # (`lambda: None` is a tiny do-nothing function, used as a stand-in.)
    monkeypatch.setattr("dotenv.load_dotenv", lambda: None)

    # Variable is missing.
    monkeypatch.delenv(name)
    with pytest.raises(RuntimeError, match=name):
        spec.loader.exec_module(module)

    # Variable is blank.
    monkeypatch.setenv(name, "")
    with pytest.raises(RuntimeError, match=name):
        spec.loader.exec_module(module)
