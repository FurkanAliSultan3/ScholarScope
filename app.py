"""ScholarScope's Streamlit entry point and authentication screen."""

import html
import logging
import os
from pathlib import Path
from typing import Any

import streamlit as st

from components.ui import hero, metric_card, render_sidebar, setup_page
from core.auth import current_user, sign_in, sign_up
from core.config import check_required_secrets
from core import db
from core.supabase_client import check_supabase_connection, get_client


logger = logging.getLogger(__name__)


def _user_value(user: Any, key: str, default: Any = None) -> Any:
    if isinstance(user, dict):
        return user.get(key, default)
    return getattr(user, key, default)


@st.cache_data(ttl=60, show_spinner=False)
def _cached_user_overview(user_id: str, _client: Any) -> dict[str, Any]:
    return db.get_user_overview(_client)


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
    display_name = metadata.get("display_name") if isinstance(metadata, dict) else None
    email = str(_user_value(user, "email", "") or "")
    name = str(display_name or email.partition("@")[0] or "researcher")
    render_sidebar()
    user_id = str(_user_value(user, "id", "") or "")
    try:
        overview = _cached_user_overview(user_id, get_client())
    except Exception:
        logger.exception("Could not load the home overview")
        st.error("Your research overview could not be loaded. Please try again.")
        st.stop()

    counts = overview["counts"]
    st.markdown(
        f"<h1>Welcome back, {html.escape(name)}</h1>",
        unsafe_allow_html=True,
    )
    st.caption("Your research workspace, ready when you are.")

    st.subheader("Continue where you left off")
    continue_columns = st.columns(3)
    last_chat = overview.get("last_chat_session")
    with continue_columns[0]:
        with st.container(border=True):
            st.markdown("#### ✧ Last chat")
            if last_chat:
                st.text(str(last_chat.get("title") or "New chat"))
                if st.button("Open chat", key="home-open-chat", use_container_width=True):
                    st.session_state["open_chat_id"] = str(last_chat.get("id") or "")
                    st.switch_page("pages/4_Agent_Chat.py")
            else:
                st.caption("No chats yet. Ask the agent about a processed paper.")
                st.page_link("pages/4_Agent_Chat.py", label="Open Agent Chat")

    last_workspace_item = overview.get("last_workspace_item")
    with continue_columns[1]:
        with st.container(border=True):
            st.markdown("#### ⌘ Last workspace result")
            if last_workspace_item:
                st.text(str(last_workspace_item.get("title") or "Research result"))
                st.text(str(last_workspace_item.get("summary") or ""))
                st.page_link("pages/5_Workspace.py", label="Open Workspace")
            else:
                st.caption("Your maps, comparisons, and briefs will appear here.")
                st.page_link("pages/5_Workspace.py", label="Explore Workspace")

    newest_papers = overview.get("newest_saved_papers") or []
    with continue_columns[2]:
        with st.container(border=True):
            st.markdown("#### ◇ Newest saved papers")
            if newest_papers:
                for row in newest_papers[:5]:
                    paper = row.get("papers") or {}
                    st.text(str(paper.get("title") or "Untitled paper"))
            else:
                st.caption("Saved papers will appear here.")
            st.page_link("pages/3_Library.py", label="Open Library")

    st.subheader("How to use ScholarScope")
    steps = [
        (
            "⌕",
            "Search papers",
            "Find research across scholarly sources.",
            "pages/2_Search.py",
            counts["searches"] > 0,
        ),
        (
            "◇",
            "Save and process papers in Library",
            "Prepare a paper for evidence-based answers.",
            "pages/3_Library.py",
            any(
                overview["status_counts"].get(status, 0)
                for status in ("ready", "abstract_only")
            ),
        ),
        (
            "✧",
            "Ask the agent and test your theory in Agent Chat",
            "Ask questions grounded in your processed papers.",
            "pages/4_Agent_Chat.py",
            counts["user_messages"] > 0,
        ),
        (
            "⌘",
            "Use Workspace to map, compare and merge papers",
            "Explore how your papers connect.",
            "pages/5_Workspace.py",
            counts["workspace_items"] > 0,
        ),
        (
            "▤",
            "Check your activity in Dashboard",
            "Track your research progress over time.",
            "pages/1_Dashboard.py",
            bool(st.session_state.get("dashboard_visited")),
        ),
    ]
    completed = sum(1 for step in steps if step[4])
    st.progress(completed / len(steps), text=f"{completed} of {len(steps)} steps complete")
    first_incomplete = next(
        (index for index, step in enumerate(steps) if not step[4]), None
    )
    st.markdown(
        """
        <style>
        .ss-guide-step { min-height: 148px; padding: 14px; border: 1px solid rgba(0,229,255,.2);
          border-radius: 16px; background: rgba(17,26,46,.6); }
        .ss-guide-step-current { border-color: #00E5FF; animation: ss-step-pulse 1.8s ease-in-out infinite; }
        .ss-step-head { display:flex; align-items:center; gap:9px; color:#00E5FF; font-size:1.2rem; }
        .ss-step-number { font-weight:700; font-size:.9rem; }
        .ss-step-check { margin-left:auto; color:#2ECC71; text-shadow:0 0 12px #2ECC71; font-size:1.3rem; }
        .ss-step-title { margin-top:9px; color:#E6F1FF; font-weight:700; }
        .ss-step-help { margin-top:4px; color:#8AA0C0; font-size:.82rem; }
        @keyframes ss-step-pulse { 50% { box-shadow:0 0 18px rgba(0,229,255,.35); } }
        </style>
        """,
        unsafe_allow_html=True,
    )
    step_columns = st.columns(5)
    for index, (icon, title, help_text, target, done) in enumerate(steps):
        card_class = "ss-guide-step"
        if index == first_incomplete:
            card_class += " ss-guide-step-current"
        check = "✓" if done else ""
        with step_columns[index]:
            st.markdown(
                f"""
                <div class="{card_class}">
                  <div class="ss-step-head">
                    <span class="ss-step-number">{index + 1}</span>
                    <span>{html.escape(icon)}</span>
                    <span class="ss-step-check">{check}</span>
                  </div>
                  <div class="ss-step-title">{html.escape(title)}</div>
                  <div class="ss-step-help">{html.escape(help_text)}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            st.page_link(target, label=title, use_container_width=True)

    st.subheader("Your research at a glance")
    metrics = st.columns(4)
    for column, label, value, icon in (
        (metrics[0], "Papers saved", counts["saved_papers"], "◇"),
        (metrics[1], "Searches", counts["searches"], "⌕"),
        (metrics[2], "Chats", counts["chats"], "✧"),
        (metrics[3], "Workspace results", counts["workspace_items"], "⌘"),
    ):
        with column:
            metric_card(label, value, icon)
