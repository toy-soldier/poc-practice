"""The Streamlit pages. All the logic is in the backend: this only shows forms."""

import api
import streamlit as st

st.set_page_config(page_title="POC practice")


def show_flash_message() -> None:
    """Show, once, a message left by the previous page."""
    flash = st.session_state.pop("flash", None)
    if flash is None:
        return
    kind, text = flash
    if kind == "success":
        st.success(text)
    else:
        st.warning(text)


def show_login_page() -> None:
    show_flash_message()
    login_tab, register_tab = st.tabs(["Log in", "Register"])

    with login_tab:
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
                st.rerun()

    with register_tab:
        with st.form("register"):
            username = st.text_input("Username", key="register_username")
            password = st.text_input(
                "Password", type="password", key="register_password"
            )
            submitted = st.form_submit_button("Create account")
        if submitted:
            try:
                api.register(username, password)
            except api.ApiError as error:
                st.error(str(error))
            else:
                st.success("Account created. You can now log in.")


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
        st.session_state["flash"] = (
            "warning",
            "Your session expired. Please log in again.",
        )
        st.rerun()
    except api.PasswordChangeRequired:
        st.rerun()
    except api.ApiError as error:
        st.error(str(error))


main()
