"""ScholarScope's Streamlit entry point and authentication screen."""

import os
from pathlib import Path
from typing import Any

import streamlit as st

from components.ui import hero, render_sidebar, setup_page
from core.auth import current_user, sign_in, sign_up
from core.config import check_required_secrets
from core.supabase_client import check_supabase_connection


setup_page("ScholarScope")


REQUIRED_SECRETS = ["SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY", "GEMINI_API_KEY"]
missing_secrets = check_required_secrets(REQUIRED_SECRETS)

user: Any | None = current_user() if not missing_secrets else None
if user is None:
    hero()
    if missing_secrets:
        st.error(
            "Configure these required app secrets to continue: "
            + ", ".join(missing_secrets)
        )
    left, center, right = st.columns([1, 1.4, 1])
    with center:
        with st.container(border=True):
            st.subheader("Welcome to the research lab")
            login_tab, signup_tab = st.tabs(["Log in", "Sign up"])
            with login_tab:
                with st.form("login_form"):
                    email = st.text_input("Email", key="login_email")
                    password = st.text_input(
                        "Password", type="password", key="login_password"
                    )
                    submitted = st.form_submit_button(
                        "Log in",
                        use_container_width=True,
                        disabled=bool(missing_secrets),
                    )
                if submitted and not missing_secrets and sign_in(email, password):
                    st.rerun()
            with signup_tab:
                with st.form("signup_form"):
                    display_name = st.text_input("Name", key="signup_name")
                    email = st.text_input("Email", key="signup_email")
                    password = st.text_input(
                        "Password", type="password", key="signup_password"
                    )
                    submitted = st.form_submit_button(
                        "Create account",
                        use_container_width=True,
                        disabled=bool(missing_secrets),
                    )
                if (
                    submitted
                    and not missing_secrets
                    and sign_up(email, password, display_name)
                ):
                    if current_user() is not None:
                        st.rerun()
                    st.success("Your account was created. You can now log in.")

    show_setup_check = bool(missing_secrets) or st.query_params.get("debug") == "1"
    if show_setup_check:
        with st.expander("Setup check"):
            st.write(f"Current working directory: {os.getcwd()}")
            secrets_path = Path(".streamlit") / "secrets.toml"
            st.write(
                f".streamlit/secrets.toml exists relative to it: "
                f"{'yes' if secrets_path.is_file() else 'no'}"
            )
            for secret_name in REQUIRED_SECRETS:
                status = "missing" if secret_name in missing_secrets else "found"
                st.write(f"{secret_name}: {status}")
            connected, diagnosis = check_supabase_connection()
            state = "PASS" if connected else "FAIL"
            st.write(f"Supabase connection: {state} — {diagnosis}")
    if missing_secrets:
        st.stop()
else:
    metadata = (
        user.get("user_metadata")
        if isinstance(user, dict)
        else getattr(user, "user_metadata", None)
    )
    display_name = (
        metadata.get("display_name") if isinstance(metadata, dict) else None
    )
    render_sidebar()
    st.title("Welcome to ScholarScope")
    if display_name:
        st.text(f"Hello, {display_name}")
    st.write(
        "Your AI research workspace for discovering papers, organizing a library, "
        "and exploring evidence."
    )
    page_columns = st.columns(3)
    page_columns[0].page_link("pages/1_Dashboard.py", label="Dashboard")
    page_columns[1].page_link("pages/2_Search.py", label="Search papers")
    page_columns[2].page_link("pages/3_Library.py", label="Your library")
