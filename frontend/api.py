"""Talks to the backend over HTTP. It knows nothing about the page layout.

The tokens live in `st.session_state`, which stays on the Streamlit server and
is never sent to the browser. This module must never import backend code.
"""

import os

import requests
import streamlit as st

# In Docker this will point at the backend container instead.
API_URL = os.getenv("API_URL", "http://127.0.0.1:8000")
TIMEOUT_SECONDS = 10


# The three classes below contain only a docstring. They exist so the code can
# raise and catch them by name.
class ApiError(Exception):
    """The backend refused a request, or could not be reached."""


class SessionExpired(Exception):
    """The tokens no longer work. The user has to log in again."""


class PasswordChangeRequired(Exception):
    """The backend wants the user to change their password first."""


# `**kwargs` passes along any extra arguments, such as `json=` or `data=`.
def _send(method: str, path: str, **kwargs) -> requests.Response:
    try:
        return requests.request(
            method, API_URL + path, timeout=TIMEOUT_SECONDS, **kwargs
        )
    except requests.RequestException:
        raise ApiError("Cannot reach the server. Please try again later.")


def _message(response: requests.Response) -> str:
    """The error text from a backend response."""
    try:
        detail = response.json()["detail"]
    except (ValueError, KeyError, TypeError):
        return f"Unexpected response from the server ({response.status_code})."
    # Most errors carry a plain text `detail`:
    #   {"detail": "Username already taken"}
    # A validation error (422) carries a list instead, one entry per bad field:
    #   {"detail": [{"type": "string_too_short",
    #                "loc": ["body", "password"],
    #                "msg": "String should have at least 8 characters",
    #                "input": "short",
    #                "ctx": {"min_length": 8}}]}
    # `loc` is the path to the field, so `loc[-1]` is the field's name. Joined
    # for two bad fields, the result looks like:
    #   "username: String should have at least 3 characters;
    #    password: String should have at least 8 characters"
    if isinstance(detail, list):
        return "; ".join(f"{item['loc'][-1]}: {item['msg']}" for item in detail)
    return str(detail)


def _clear_session() -> None:
    for key in ("access_token", "refresh_token", "must_change_password"):
        # pop(key, None) removes the key, and does nothing if it is not there.
        st.session_state.pop(key, None)


def _send_with_token(method: str, path: str, **kwargs) -> requests.Response:
    headers = {"Authorization": f"Bearer {st.session_state['access_token']}"}
    return _send(method, path, headers=headers, **kwargs)


def _refresh_access_token() -> bool:
    """Get a new access token. False means the refresh token is no good."""
    response = _send(
        "POST",
        "/auth/refresh",
        json={"refresh_token": st.session_state["refresh_token"]},
    )
    if response.status_code == 401:
        return False
    if response.status_code != 200:
        raise ApiError(_message(response))
    st.session_state["access_token"] = response.json()["access_token"]
    return True


def _authorized_request(method: str, path: str, **kwargs) -> requests.Response:
    """Send a request with the access token, refreshing the token once if needed."""
    response = _send_with_token(method, path, **kwargs)

    # A 401 usually means the access token expired: get a new one, try once more.
    if response.status_code == 401 and _refresh_access_token():
        response = _send_with_token(method, path, **kwargs)  # one retry
    if response.status_code == 401:
        _clear_session()
        raise SessionExpired

    if response.status_code == 403 and _message(response) == "Password change required":
        st.session_state["must_change_password"] = True
        raise PasswordChangeRequired
    return response


def register(username: str, password: str) -> None:
    response = _send(
        "POST", "/auth/register", json={"username": username, "password": password}
    )
    if response.status_code != 201:
        raise ApiError(_message(response))


def login(username: str, password: str) -> None:
    # The backend's login takes form data (data=), not JSON (json=).
    response = _send(
        "POST", "/auth/login", data={"username": username, "password": password}
    )
    if response.status_code != 200:
        raise ApiError(_message(response))
    body = response.json()
    st.session_state["access_token"] = body["access_token"]
    st.session_state["refresh_token"] = body["refresh_token"]
    st.session_state["must_change_password"] = body["must_change_password"]


def logout() -> None:
    """Revoke the refresh token on the server, then forget the tokens here."""
    try:
        _send(
            "POST",
            "/auth/logout",
            json={"refresh_token": st.session_state["refresh_token"]},
        )
    except ApiError:
        pass  # we are leaving anyway, and the refresh token expires by itself
    _clear_session()


def get_me() -> dict:
    response = _authorized_request("GET", "/me")
    if response.status_code != 200:
        raise ApiError(_message(response))
    return response.json()


def change_password(current_password: str, new_password: str) -> str:
    """Change the password. Returns the backend's message."""
    response = _authorized_request(
        "POST",
        "/auth/change-password",
        json={"current_password": current_password, "new_password": new_password},
    )
    if response.status_code != 200:
        raise ApiError(_message(response))
    _clear_session()  # the backend has signed us out everywhere
    return response.json()["message"]
