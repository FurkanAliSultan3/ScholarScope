"""Search scholarly sources and save papers to the user's library."""

from datetime import date
from typing import Any

import streamlit as st

from components.ui import paper_card, render_sidebar, setup_page
from core import db
from core.auth import require_login
from core.supabase_client import get_client
from search.aggregator import search_papers


@st.cache_data(ttl=3600, show_spinner=False)
def _cached_search(
    query: str,
    sources: tuple[str, ...],
    limit_per_source: int,
    year_from: int,
    year_to: int,
    open_access_only: bool,
    sort: str,
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Cache provider results while leaving database writes outside the cache."""
    return search_papers(
        query=query,
        sources=sources,
        limit_per_source=limit_per_source,
        year_from=year_from,
        year_to=year_to,
        open_access_only=open_access_only,
        sort=sort,
    )


def _user_id(user: Any) -> str:
    """Return a user's Supabase ID from either dictionary or SDK model data."""
    value = user.get("id") if isinstance(user, dict) else getattr(user, "id", None)
    if not value:
        raise ValueError("The signed-in user has no ID.")
    return str(value)


def _source_name(source: str) -> str:
    """Format provider keys for page messages."""
    return {
        "openalex": "OpenAlex",
        "arxiv": "arXiv",
        "semantic_scholar": "Semantic Scholar",
    }.get(source, source.replace("_", " ").title())


setup_page("Search")
user = require_login()
render_sidebar()
st.title("Search papers")
st.caption("Discover research across OpenAlex, arXiv, and Semantic Scholar.")

prefill_query = st.session_state.pop("prefill_query", None)
if prefill_query is not None:
    st.session_state["search_query"] = str(prefill_query)

current_year = date.today().year
with st.form("paper_search_form"):
    query = st.text_input("Search terms", key="search_query")
    source_columns = st.columns(3)
    with source_columns[0]:
        use_openalex = st.checkbox("OpenAlex", value=True)
    with source_columns[1]:
        use_arxiv = st.checkbox("arXiv", value=True)
    with source_columns[2]:
        use_semantic_scholar = st.checkbox("Semantic Scholar", value=False)

    filter_columns = st.columns([2, 1, 1])
    with filter_columns[0]:
        year_from, year_to = st.slider(
            "Publication years",
            min_value=1900,
            max_value=current_year,
            value=(1900, current_year),
        )
    with filter_columns[1]:
        open_access_only = st.checkbox("Open access only")
    with filter_columns[2]:
        sort_label = st.selectbox("Sort by", ["Relevance", "Citations", "Year"])
        limit_per_source = st.selectbox("Results per source", [10, 20, 30], index=1)

    submitted = st.form_submit_button("Search", type="primary")

if submitted:
    selected_sources = tuple(
        source
        for enabled, source in (
            (use_openalex, "openalex"),
            (use_arxiv, "arxiv"),
            (use_semantic_scholar, "semantic_scholar"),
        )
        if enabled
    )
    if not query.strip():
        st.warning("Enter a search query.")
    elif not selected_sources:
        st.warning("Select at least one search source.")
    else:
        sort_key = {
            "Relevance": "relevance",
            "Citations": "citations",
            "Year": "year",
        }[sort_label]
        filters = {
            "sources": list(selected_sources),
            "year_from": year_from,
            "year_to": year_to,
            "open_access_only": open_access_only,
            "sort": sort_key,
            "limit_per_source": limit_per_source,
        }
        try:
            source_labels = " and ".join(
                _source_name(source) for source in selected_sources
            )
            with st.spinner(f"Searching {source_labels}..."):
                papers, errors = _cached_search(
                    query.strip(),
                    selected_sources,
                    limit_per_source,
                    year_from,
                    year_to,
                    open_access_only,
                    sort_key,
                )
            st.session_state["search_results"] = papers
            st.session_state["search_errors"] = errors
            st.session_state["search_visible_count"] = min(10, len(papers))

            client = get_client()
            try:
                stored = db.upsert_papers(client, papers)
                stored_by_key = {
                    (row.get("source"), row.get("external_id")): row
                    for row in stored
                }
                for paper in st.session_state["search_results"]:
                    row = stored_by_key.get(
                        (paper.get("source"), paper.get("external_id"))
                    )
                    if row and row.get("id"):
                        paper["id"] = row["id"]
            except Exception:
                st.session_state["search_errors"]["database"] = (
                    "Search results could not be saved to the shared paper cache."
                )
            try:
                db.log_search(
                    client,
                    _user_id(user),
                    query.strip(),
                    filters=filters,
                    result_count=len(papers),
                )
            except Exception:
                st.session_state["search_errors"]["search_history"] = (
                    "This search could not be added to your search history."
                )
        except Exception:
            st.error("Search could not be completed. Please try again.")

errors = st.session_state.get("search_errors", {})
for source, message in errors.items():
    st.warning(f"{_source_name(source)}: {message}")

results = st.session_state.get("search_results", [])
if results:
    try:
        client = get_client()
        saved_ids = db.get_saved_paper_ids(client)
    except Exception:
        saved_ids = set()
        st.error("Your saved-paper list could not be loaded.")

    visible_count = min(
        int(st.session_state.get("search_visible_count", 10)), len(results)
    )
    st.subheader(f"Results ({len(results)})")
    for index, paper in enumerate(results[:visible_count]):
        with st.container(border=True):
            paper_card(paper)
        paper_id = paper.get("id")
        if paper_id and str(paper_id) in saved_ids:
            st.button("Saved", key=f"paper-saved-{paper_id}", disabled=True)
        elif paper_id:
            if st.button("Save to library", key=f"paper-save-{paper_id}"):
                try:
                    db.save_paper(
                        get_client(),
                        _user_id(user),
                        str(paper_id),
                        ingest_status="pending",
                    )
                    st.toast("Paper saved to your library.")
                    st.rerun()
                except Exception:
                    st.error("Could not save this paper. Please try again.")
        else:
            st.button(
                "Save unavailable",
                key=f"paper-unavailable-{index}",
                disabled=True,
            )

    if visible_count < len(results):
        if st.button("Show more", key="search-show-more"):
            st.session_state["search_visible_count"] = min(
                visible_count + 10, len(results)
            )
            st.rerun()
elif "search_results" in st.session_state:
    st.info("No papers matched this search. Try different terms or filters.")
