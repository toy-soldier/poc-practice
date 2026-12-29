"""The Streamlit pages. All the logic is in the backend: this only shows forms."""

import streamlit as st

# `api` is the file api.py, next to this one.
import api

st.set_page_config(page_title="POC practice")


def show_flash_message() -> None:
    """Show, once, a message left by the previous page."""
    # pop(key, None) takes the value out, so the message is shown only once.
    flash = st.session_state.pop("flash", None)
    if flash is None:
        return
    # `flash` is a pair: the kind of message, and its text.
    kind, text = flash
    if kind == "success":
        st.success(text)
    else:
        st.warning(text)


def show_login_page() -> None:
    show_flash_message()
    st.caption("Accounts are created by an administrator.")
    # A form sends all its fields together when the button is pressed, instead
    # of rerunning the page on every keystroke.
    with st.form("login"):
        username = st.text_input("Username", key="login_username")
        password = st.text_input("Password", type="password", key="login_password")
        submitted = st.form_submit_button("Log in")
    if submitted:
        try:
            api.login(username, password)
        except api.ApiError as error:
            st.error(str(error))
        else:
            # Runs only if login raised no error. Redraw the page for the
            # logged-in user.
            st.rerun()


def show_change_password_form() -> None:
    with st.form("change_password"):
        current_password = st.text_input("Current password", type="password")
        new_password = st.text_input("New password", type="password")
        submitted = st.form_submit_button("Change password")
    if submitted:
        try:
            message = api.change_password(current_password, new_password)
        except api.ApiError as error:
            st.error(str(error))
        else:
            st.session_state["flash"] = ("success", message)
            st.rerun()


def show_forced_change_page() -> None:
    st.warning("You must change your password before you can continue.")
    show_change_password_form()
    if st.button("Log out"):
        api.logout()
        st.rerun()


def show_home_page() -> None:
    user = api.get_me()
    st.header(f"Hello, {user['username']}")
    if st.button("Log out"):
        api.logout()
        st.rerun()
    with st.expander("Change password"):
        show_change_password_form()


def main() -> None:
    st.title("POC practice")
    try:
        if "access_token" not in st.session_state:
            show_login_page()
        elif st.session_state.get("must_change_password"):
            show_forced_change_page()
        else:
            show_home_page()
    except api.SessionExpired:
        # The tokens stopped working: leave a message for the login page, go there.
        st.session_state["flash"] = (
            "warning",
            "Your session expired. Please log in again.",
        )
        st.rerun()
    except api.PasswordChangeRequired:
        # The account was flagged: redraw, and the forced change page appears.
        st.rerun()
    except api.ApiError as error:
        st.error(str(error))


# Streamlit runs this whole file, top to bottom, on every click, so main() is
# called at module level and not under `if __name__ == "__main__":`.
main()
