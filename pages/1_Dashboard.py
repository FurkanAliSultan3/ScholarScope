"""Display research activity, visual analytics, and library management."""

import html
import logging
from typing import Any

import plotly.graph_objects as go
import streamlit as st

from components.ui import metric_card, render_sidebar, setup_page, status_badge
from core import db
from core.auth import require_login
from core.supabase_client import get_client


logger = logging.getLogger(__name__)
_PALETTE = {
    "cyan": "#00E5FF",
    "violet": "#7C4DFF",
    "green": "#2ECC71",
    "amber": "#FFB020",
    "pink": "#FF5FA2",
}
_STATUS_COLORS = {
    "pending": _PALETTE["amber"],
    "processing": _PALETTE["violet"],
    "ready": _PALETTE["green"],
    "abstract_only": _PALETTE["cyan"],
    "failed": _PALETTE["pink"],
}


def _read(user: Any, key: str, default: Any = None) -> Any:
    if isinstance(user, dict):
        return user.get(key, default)
    return getattr(user, key, default)


@st.cache_data(ttl=60, show_spinner=False)
def _cached_user_overview(user_id: str, _client: Any) -> dict[str, Any]:
    return db.get_user_overview(_client)


def _style_figure(figure: go.Figure, height: int = 340) -> go.Figure:
    figure.update_layout(
        template="plotly_dark",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font={"color": "#E6F1FF"},
        margin={"l": 20, "r": 20, "t": 28, "b": 24},
        height=height,
        legend={"orientation": "h", "y": 1.12},
    )
    return figure


setup_page("Dashboard")
user = require_login()
render_sidebar()
st.session_state["dashboard_visited"] = True
st.title("Dashboard")

user_id = str(_read(user, "id") or "")
try:
    client = get_client()
    overview = _cached_user_overview(user_id, client)
except Exception:
    logger.exception("Could not load Dashboard overview")
    st.error("Your Dashboard could not be loaded. Check your connection and retry.")
    st.stop()

counts = overview["counts"]
metrics = st.columns(4)
for column, label, value, icon in (
    (metrics[0], "Searches", counts["searches"], "⌕"),
    (metrics[1], "Saved papers", counts["saved_papers"], "◇"),
    (metrics[2], "Chat sessions", counts["chats"], "✧"),
    (metrics[3], "Workspace results", counts["workspace_items"], "⌘"),
):
    with column:
        metric_card(label, value, icon)

st.subheader("Research activity · last 14 days")
activity = overview["activity"]
activity_series = (
    ("searches", "Searches", _PALETTE["cyan"]),
    ("saved_papers", "Saved papers", _PALETTE["violet"]),
    ("user_chat_messages", "Your chat messages", _PALETTE["green"]),
    ("workspace_items", "Workspace items", _PALETTE["amber"]),
)
if not any(row[key] for row in activity for key, _, _ in activity_series):
    st.info("Your daily activity will appear here as you search, save, chat, and work.")
else:
    figure = go.Figure()
    for key, label, color in activity_series:
        figure.add_trace(
            go.Scatter(
                x=[row["date"] for row in activity],
                y=[row[key] for row in activity],
                mode="lines+markers",
                name=label,
                line={"color": color, "width": 2},
                marker={"size": 5},
            )
        )
    figure.update_yaxes(rangemode="tozero", gridcolor="rgba(138,160,192,.16)")
    st.plotly_chart(
        _style_figure(figure, 380),
        use_container_width=True,
        config={"displayModeBar": False},
    )

left, right = st.columns(2)
with left:
    st.subheader("Library status")
    statuses = overview["status_counts"]
    status_values = [(key, value) for key, value in statuses.items() if value]
    if not status_values:
        st.info("Saved paper processing statuses will appear here.")
    else:
        figure = go.Figure(
            go.Pie(
                labels=[key.replace("_", " ").title() for key, _ in status_values],
                values=[value for _, value in status_values],
                hole=0.62,
                marker={
                    "colors": [_STATUS_COLORS[key] for key, _ in status_values],
                    "line": {"color": "#10182A", "width": 2},
                },
                textinfo="label+value",
            )
        )
        st.plotly_chart(
            _style_figure(figure),
            use_container_width=True,
            config={"displayModeBar": False},
        )

with right:
    st.subheader("Papers per source")
    sources = overview["source_counts"]
    if not sources:
        st.info("Source totals will appear after you save papers.")
    else:
        source_items = sorted(sources.items(), key=lambda item: (-item[1], item[0]))
        figure = go.Figure(
            go.Bar(
                x=[html.escape(name) for name, _ in source_items],
                y=[value for _, value in source_items],
                marker_color=_PALETTE["cyan"],
            )
        )
        figure.update_yaxes(rangemode="tozero", gridcolor="rgba(138,160,192,.16)")
        st.plotly_chart(
            _style_figure(figure),
            use_container_width=True,
            config={"displayModeBar": False},
        )

left, right = st.columns(2)
with left:
    st.subheader("Papers per year")
    years = overview["year_counts"]
    if not years:
        st.info("Publication years will appear after you save papers.")
    else:
        year_items = sorted(
            years.items(),
            key=lambda item: (item[0] == "Unknown", item[0]),
        )
        figure = go.Figure(
            go.Bar(
                x=[html.escape(year) for year, _ in year_items],
                y=[value for _, value in year_items],
                marker_color=_PALETTE["violet"],
            )
        )
        figure.update_yaxes(rangemode="tozero", gridcolor="rgba(138,160,192,.16)")
        st.plotly_chart(
            _style_figure(figure),
            use_container_width=True,
            config={"displayModeBar": False},
        )

with right:
    st.subheader("Top topics")
    topics = overview["top_topics"]
    if not topics:
        st.info("Topics will appear after concepts have been extracted from your papers.")
    else:
        figure = go.Figure(
            go.Bar(
                x=[topic["count"] for topic in topics],
                y=[html.escape(topic["name"]) for topic in topics],
                orientation="h",
                marker_color=_PALETTE["pink"],
            )
        )
        figure.update_yaxes(autorange="reversed")
        figure.update_xaxes(rangemode="tozero", gridcolor="rgba(138,160,192,.16)")
        st.plotly_chart(
            _style_figure(figure),
            use_container_width=True,
            config={"displayModeBar": False},
        )

st.subheader("Recent searches")
try:
    recent_searches = db.get_search_history(client, limit=8)
except Exception:
    logger.exception("Could not load recent searches")
    st.error("Recent searches could not be loaded.")
    recent_searches = []

if recent_searches:
    for index, item in enumerate(recent_searches):
        columns = st.columns([4, 1])
        columns[0].text(str(item.get("query") or ""))
        if columns[1].button("Search again", key=f"dashboard-search-{index}"):
            st.session_state["prefill_query"] = str(item.get("query") or "")
            st.switch_page("pages/2_Search.py")
else:
    st.caption("Your searches will appear here.")

st.subheader("Recently saved")
newest_papers = overview["newest_saved_papers"]
if newest_papers:
    for row in newest_papers:
        paper = row.get("papers") or {}
        columns = st.columns([5, 1])
        columns[0].text(str(paper.get("title") or "Untitled paper"))
        with columns[1]:
            status_badge(str(row.get("ingest_status") or "pending"))
else:
    st.caption("Papers you save will appear here.")

st.subheader("Manage")
try:
    saved_papers = db.list_saved_papers(client)
except Exception:
    logger.exception("Could not load saved papers for management")
    st.error("Your saved papers could not be loaded for management.")
    saved_papers = []

if saved_papers:
    headings = st.columns([5, 2, 1])
    headings[0].markdown("**Paper**")
    headings[1].markdown("**Status**")
    headings[2].markdown("**Action**")
    for index, row in enumerate(saved_papers):
        paper = row.get("papers") or {}
        if isinstance(paper, list):
            paper = paper[0] if paper else {}
        paper_id = str(row.get("paper_id") or "")
        columns = st.columns([5, 2, 1])
        columns[0].text(str(paper.get("title") or "Untitled paper"))
        with columns[1]:
            status_badge(str(row.get("ingest_status") or "pending"))
        if columns[2].button("Remove", key=f"dashboard-remove-{index}"):
            st.session_state["dashboard_confirm_remove"] = paper_id
            st.rerun()

        if st.session_state.get("dashboard_confirm_remove") == paper_id:
            st.warning("Remove this paper from your library?")
            confirm, cancel = st.columns(2)
            if confirm.button("Confirm remove", key=f"dashboard-confirm-remove-{index}"):
                try:
                    db.remove_saved_paper(client, paper_id)
                    st.session_state.pop("dashboard_confirm_remove", None)
                    _cached_user_overview.clear()
                    st.toast("Paper removed from your library.")
                    st.rerun()
                except Exception:
                    logger.exception("Could not remove saved paper")
                    st.error("The paper could not be removed. Please try again.")
            if cancel.button("Cancel", key=f"dashboard-cancel-remove-{index}"):
                st.session_state.pop("dashboard_confirm_remove", None)
                st.rerun()
else:
    st.info("Your library is empty. Search for papers and save them here.")
    st.page_link("pages/2_Search.py", label="Search papers")

if st.button("Clear search history"):
    st.session_state["dashboard_confirm_clear_searches"] = True
if st.session_state.get("dashboard_confirm_clear_searches"):
    st.warning("Clear all of your saved search history? This cannot be undone.")
    confirm, cancel = st.columns(2)
    if confirm.button("Confirm clear history"):
        try:
            db.clear_search_history(client, user_id)
            st.session_state.pop("dashboard_confirm_clear_searches", None)
            _cached_user_overview.clear()
            st.toast("Search history cleared.")
            st.rerun()
        except Exception:
            logger.exception("Could not clear search history")
            st.error("Search history could not be cleared. Please try again.")
    if cancel.button("Cancel", key="dashboard-cancel-clear-history"):
        st.session_state.pop("dashboard_confirm_clear_searches", None)
        st.rerun()
