"""Manage Supabase authentication and per-session user tokens."""

import time
from typing import Any

import streamlit as st

from core.config import get_secret
from core.supabase_client import get_client


_SESSION_KEYS = (
    "scholarscope_user",
    "scholarscope_access_token",
    "scholarscope_refresh_token",
    "scholarscope_expires_at",
    "scholarscope_supabase_client",
)


def _value(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _new_client() -> Any:
    return get_client(refresh_expired=False)


def _store_session(session: Any) -> bool:
    access_token = _value(session, "access_token")
    refresh_token = _value(session, "refresh_token")
    user = _value(session, "user")
    if not access_token or user is None:
        return False
    expires_at = _value(session, "expires_at")
    if expires_at is None:
        expires_in = _value(session, "expires_in")
        expires_at = time.time() + int(expires_in or 3600)
    st.session_state["scholarscope_user"] = user
    st.session_state["scholarscope_access_token"] = access_token
    st.session_state["scholarscope_refresh_token"] = refresh_token
    st.session_state["scholarscope_expires_at"] = float(expires_at)
    return True


def _clear_session() -> None:
    for key in _SESSION_KEYS:
        st.session_state.pop(key, None)


def _error_message(error: Exception, action: str) -> str:
    message = str(error).lower()
    if "invalid api key" in message:
        return (
            "Supabase rejected the API key. Check SUPABASE_PUBLISHABLE_KEY "
            "(full key, no spaces), run pip install -U supabase, and make sure "
            "the project is not paused."
        )
    if action == "sign in" and (
        "invalid login credentials" in message or "invalid_credentials" in message
    ):
        return "Incorrect email or password. Please try again."
    if "user already registered" in message or "already registered" in message:
        return "An account with this email already exists. Please sign in instead."
    if "email not confirmed" in message:
        return "Please confirm your email before signing in."
    return f"{action.capitalize()} failed. Check your connection and try again."


def sign_up(email: str, password: str, display_name: str = "") -> bool:
    """Create an account and store its session when Supabase returns one."""
    try:
        response = _new_client().auth.sign_up(
            {
                "email": email,
                "password": password,
                "options": {"data": {"display_name": display_name}},
            }
        )
        session = _value(response, "session")
        if session is not None:
            _store_session(session)
        return True
    except Exception as error:
        st.error(_error_message(error, "sign up"))
        return False


def sign_in(email: str, password: str) -> bool:
    """Authenticate an account and retain its user and tokens in session state."""
    try:
        response = _new_client().auth.sign_in_with_password(
            {"email": email, "password": password}
        )
        if not _store_session(_value(response, "session")):
            st.error("Sign in failed: Supabase did not return a user session.")
            return False
        return True
    except Exception as error:
        st.error(_error_message(error, "sign in"))
        return False


def refresh_session() -> bool:
    """Refresh an expired access token using the stored refresh token."""
    refresh_token = st.session_state.get("scholarscope_refresh_token")
    if not refresh_token:
        _clear_session()
        return False
    try:
        response = _new_client().auth.refresh_session(refresh_token)
        if _store_session(_value(response, "session")):
            return True
        _clear_session()
        return False
    except Exception:
        _clear_session()
        st.error("Your session could not be refreshed. Please sign in again.")
        return False


def sign_out() -> None:
    """Sign out from Supabase and clear this browser session's credentials."""
    try:
        get_client().auth.sign_out()
    except Exception:
        st.error("Could not contact Supabase while signing out. Please try again.")
    finally:
        _clear_session()


def current_user() -> Any | None:
    """Return the active user, refreshing an expired session when possible."""
    user = st.session_state.get("scholarscope_user")
    if user is None:
        return None
    expires_at = st.session_state.get("scholarscope_expires_at")
    if expires_at and float(expires_at) <= time.time():
        if not refresh_session():
            return None
    return st.session_state.get("scholarscope_user")


def require_login() -> Any:
    """Stop the current page with a friendly link when authentication is missing."""
    user = current_user()
    if user is None:
        st.info("Please log in to access this page.")
        st.page_link("app.py", label="Return to the login page")
        st.stop()
    return user
