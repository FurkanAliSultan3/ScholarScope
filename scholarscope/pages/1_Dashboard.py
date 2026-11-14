"""Display research activity, recent searches, and recently saved papers."""

from typing import Any

import streamlit as st

from components.ui import metric_card, render_sidebar, setup_page, status_badge
from core import db
from core.auth import require_login
from core.supabase_client import get_client


def _paper_from_row(row: dict[str, Any]) -> dict[str, Any]:
    """Unwrap the related paper from a Supabase saved-paper row."""
    paper = row.get("papers") or {}
    return paper[0] if isinstance(paper, list) and paper else paper


setup_page("Dashboard")
user = require_login()
render_sidebar()
st.title("Dashboard")
try:
    client = get_client()
except Exception:
    st.error("Your workspace connection could not be established.")
    st.stop()

try:
    stats = db.get_dashboard_stats(client)
except Exception:
    stats = {"searches": 0, "saved_papers": 0, "chats": 0}
    st.error("Workspace statistics could not be loaded.")

metrics = st.columns(3)
with metrics[0]:
    metric_card("Searches", stats.get("searches", 0), "⌕")
with metrics[1]:
    metric_card("Saved papers", stats.get("saved_papers", 0), "◇")
with metrics[2]:
    metric_card("Chat sessions", stats.get("chats", 0), "✧")

st.subheader("Recent searches")
try:
    recent_searches = db.get_search_history(client, limit=8)
except Exception:
    recent_searches = []
    st.error("Recent searches could not be loaded.")

if recent_searches:
    for index, item in enumerate(recent_searches):
        query = str(item.get("query") or "")
        columns = st.columns([4, 1])
        columns[0].text(query)
        if columns[1].button("Search again", key=f"dashboard-search-{index}"):
            st.session_state["prefill_query"] = query
            st.switch_page("pages/2_Search.py")
else:
    st.caption("Your searches will appear here.")

st.subheader("Recently saved papers")
try:
    saved_papers = db.list_saved_papers(client, limit=5)
except Exception:
    saved_papers = []
    st.error("Recently saved papers could not be loaded.")

if saved_papers:
    for row in saved_papers:
        paper = _paper_from_row(row)
        columns = st.columns([5, 1])
        columns[0].text(str(paper.get("title") or "Untitled paper"))
        with columns[1]:
            status_badge(str(row.get("ingest_status") or "pending"))
else:
    st.caption("Papers you save will appear here.")

if not recent_searches and not saved_papers:
    st.info(
        "Get started by searching for a topic, saving papers to your library, "
        "and returning here to track your research."
    )
    guide = st.columns(3)
    guide[0].page_link("pages/2_Search.py", label="Search papers")
    guide[1].page_link("pages/3_Library.py", label="Open library")
    guide[2].page_link("pages/4_Agent_Chat.py", label="Open Agent Chat")
