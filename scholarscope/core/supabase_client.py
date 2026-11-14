"""Create a Supabase client scoped to the current Streamlit user session."""

import time
from urllib.parse import urlsplit

import requests
import streamlit as st
from supabase import Client, ClientOptions, create_client

from core.config import get_secret


_CLIENT_STATE_KEY = "scholarscope_supabase_client"


def get_client(refresh_expired: bool = True) -> Client:
    """Return a per-session Supabase client using the publishable key and user JWT."""
    url = get_secret("SUPABASE_URL")
    publishable_key = get_secret("SUPABASE_PUBLISHABLE_KEY")
    if (
        not isinstance(url, str)
        or not url
        or not isinstance(publishable_key, str)
        or not publishable_key
    ):
        raise RuntimeError(
            "Set SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY in app secrets."
        )

    access_token = st.session_state.get("scholarscope_access_token")
    expires_at = st.session_state.get("scholarscope_expires_at")
    if refresh_expired and access_token and expires_at and expires_at <= time.time():
        from core.auth import refresh_session

        refresh_session()
        access_token = st.session_state.get("scholarscope_access_token")

    cached = st.session_state.get(_CLIENT_STATE_KEY)
    if (
        isinstance(cached, tuple)
        and len(cached) == 4
        and cached[0] == url
        and cached[1] == publishable_key
        and cached[2] == access_token
    ):
        return cached[3]
    else:
        options = ClientOptions()
        options.headers["apiKey"] = str(publishable_key)
        options.headers["Authorization"] = (
            f"Bearer {access_token}" if access_token else ""
        )
        client = create_client(str(url), str(publishable_key), options)
        st.session_state[_CLIENT_STATE_KEY] = (
            url,
            publishable_key,
            access_token,
            client,
        )

    return client


def check_supabase_connection() -> tuple[bool, str]:
    """Check Auth health and the papers table using only the publishable key."""
    url = get_secret("SUPABASE_URL")
    publishable_key = get_secret("SUPABASE_PUBLISHABLE_KEY")
    if not url or not publishable_key:
        return False, "Supabase URL or publishable key is missing."
    if not isinstance(url, str) or not isinstance(publishable_key, str):
        return False, "SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY must be strings."

    try:
        parsed_url = urlsplit(url)
        port = parsed_url.port
        valid_url = (
            parsed_url.scheme in {"http", "https"}
            and bool(parsed_url.hostname)
            and parsed_url.username is None
            and parsed_url.password is None
            and (port is None or port > 0)
            and not parsed_url.query
            and not parsed_url.fragment
            and parsed_url.path in {"", "/"}
        )
    except ValueError:
        valid_url = False
    if not valid_url:
        return (
            False,
            "Invalid SUPABASE_URL. Use the project URL only, without /rest/v1 or /auth/v1.",
        )

    headers = {"apikey": str(publishable_key)}
    try:
        health = requests.get(
            f"{url}/auth/v1/health", headers=headers, timeout=10
        )
    except requests.RequestException:
        return (
            False,
            "Auth health check failed: connection error. Check SUPABASE_URL and whether the project is paused.",
        )
    if health.status_code == 401:
        return False, "Auth health check failed (401): Supabase rejected the publishable key."
    if health.status_code == 404:
        return (
            False,
            "Auth health check failed (404): wrong project URL or the project is paused.",
        )
    if not health.ok:
        return (
            False,
            f"Auth health check failed (HTTP {health.status_code}): check the project URL and publishable key.",
        )

    try:
        papers = requests.get(
            f"{url}/rest/v1/papers",
            params={"select": "id", "limit": 1},
            headers=headers,
            timeout=10,
        )
    except requests.RequestException:
        return (
            False,
            "Papers table check failed: connection error. Check SUPABASE_URL and whether the project is paused.",
        )
    if papers.status_code == 401:
        return False, "Papers table check failed (401): Supabase rejected the publishable key."
    if papers.status_code == 404 or "PGRST205" in papers.text:
        return (
            False,
            "Papers table check failed (PGRST205/404): run sql/schema.sql in the Supabase SQL editor.",
        )
    if not papers.ok:
        return (
            False,
            f"Papers table check failed (HTTP {papers.status_code}): check the API key and database schema.",
        )
    return True, "Supabase Auth and the papers table are reachable."
