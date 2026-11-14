"""Browse, annotate, and process papers saved to the user's library."""

from typing import Any

import streamlit as st

from components.ui import paper_card, render_sidebar, setup_page, status_badge
from core import db
from core.auth import require_login
from core.supabase_client import get_client
from ingest.pipeline import ingest_many, ingest_paper


def _paper_from_row(row: dict[str, Any]) -> dict[str, Any]:
    """Unwrap the related paper from a Supabase saved-paper row."""
    paper = row.get("papers") or {}
    return paper[0] if isinstance(paper, list) and paper else paper


def _ingest_record(row: dict[str, Any], paper: dict[str, Any]) -> dict[str, Any]:
    """Add saved-row and paper IDs required by the ingestion pipeline."""
    return {
        **paper,
        "paper_id": str(row.get("paper_id") or paper.get("id") or ""),
        "saved_paper_id": str(row.get("id") or ""),
    }


def _process_one(
    client: Any,
    row: dict[str, Any],
    paper: dict[str, Any],
    force: bool,
) -> str:
    """Run one ingest operation with stage and embedding progress."""
    stage_index = 0
    with st.status("Preparing paper...", expanded=True) as status:
        progress = st.progress(0)

        def report(done: int, total: int) -> None:
            nonlocal stage_index
            if total == 0:
                stages = ("Downloading PDF...", "Extracting text...")
                if stage_index < len(stages):
                    status.update(label=stages[stage_index])
                stage_index += 1
                return
            status.update(label=f"Creating embeddings {done}/{total}...")
            progress.progress(done / total)

        result = ingest_paper(
            client,
            _ingest_record(row, paper),
            progress_cb=report,
            force=force,
            error_cb=st.warning,
        )
        status.update(
            label=f"Processing finished: {result.replace('_', ' ')}.",
            state="complete" if result in {"ready", "abstract_only"} else "error",
            expanded=False,
        )
    return result


setup_page("Library")
user = require_login()
render_sidebar()
st.title("Your library")
st.caption("Open-access PDFs give the best answers; otherwise only the abstract is used.")

try:
    client = get_client()
    saved_papers = db.list_saved_papers(client)
except Exception:
    client = None
    saved_papers = []
    st.error("Your library could not be loaded. Please try again.")

pending_rows = [
    row
    for row in saved_papers
    if str(row.get("ingest_status") or "pending") in {"pending", "failed"}
]
if st.button(
    f"Process all pending ({len(pending_rows)})",
    disabled=client is None or not pending_rows,
    type="primary",
):
    with st.status("Processing saved papers...", expanded=True) as status:
        overall_progress = st.progress(0)

        def report_many(done: int, total: int) -> None:
            if total:
                overall_progress.progress(done / total)
                status.update(label=f"Processing saved papers {done}/{total}...")

        results = ingest_many(
            client,
            [
                _ingest_record(row, _paper_from_row(row))
                for row in pending_rows
            ],
            progress_cb=report_many,
        )
        ready_count = sum(result["status"] == "ready" for result in results)
        abstract_count = sum(
            result["status"] == "abstract_only" for result in results
        )
        failed_count = sum(result["status"] == "failed" for result in results)
        summary = (
            f"Processed {len(results)} papers: {ready_count} ready, "
            f"{abstract_count} abstract only, {failed_count} failed."
        )
        status.update(label=summary, state="complete", expanded=True)
    st.toast(summary)
    st.rerun()

if not saved_papers:
    st.info("Your library is empty. Search for papers and save them here.")
    st.page_link("pages/2_Search.py", label="Search papers")
else:
    title_filter = st.text_input("Filter by title")
    statuses = ["All", "pending", "processing", "ready", "abstract_only", "failed"]
    status_filter = st.selectbox("Filter by ingestion status", statuses)
    filtered: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for row in saved_papers:
        paper = _paper_from_row(row)
        status = str(row.get("ingest_status") or "pending")
        if title_filter.casefold() not in str(paper.get("title") or "").casefold():
            continue
        if status_filter != "All" and status != status_filter:
            continue
        filtered.append((row, paper))

    if not filtered:
        st.info("No saved papers match these filters.")

    for row, paper in filtered:
        saved_id = str(row.get("id") or row.get("paper_id") or "")
        paper_id = str(row.get("paper_id") or "")
        status_value = str(row.get("ingest_status") or "pending")
        with st.container(border=True):
            paper_card(paper)
            status_badge(status_value)
            if status_value == "ready" and client is not None:
                try:
                    chunk_count = db.get_chunk_count(client, paper_id)
                    st.caption(f"{chunk_count} searchable chunks")
                except Exception:
                    st.caption("Chunk count is unavailable.")

            notes_key = f"library-notes-{saved_id}"
            notes = st.text_area(
                "Notes",
                value=str(row.get("notes") or ""),
                key=notes_key,
                label_visibility="visible",
            )
            actions = st.columns(3)
            if actions[0].button("Save notes", key=f"notes-save-{saved_id}"):
                try:
                    db.update_notes(client, saved_id, notes)
                    st.toast("Notes saved.")
                except Exception:
                    st.error("Notes could not be saved. Please try again.")

            if actions[1].button("Remove", key=f"remove-{saved_id}"):
                st.session_state["confirm_remove_saved_id"] = saved_id
                st.rerun()

            reprocess = status_value in {"ready", "abstract_only"}
            process_label = "Reprocess" if reprocess else "Process for agent"
            if actions[2].button(process_label, key=f"process-{saved_id}"):
                result = _process_one(client, row, paper, force=reprocess)
                st.toast(f"Paper processing finished: {result.replace('_', ' ')}.")
                st.rerun()

            if st.session_state.get("confirm_remove_saved_id") == saved_id:
                st.warning("Remove this paper from your library?")
                confirm_columns = st.columns(2)
                if confirm_columns[0].button(
                    "Confirm remove", key=f"confirm-remove-{saved_id}"
                ):
                    try:
                        db.remove_saved_paper(client, paper_id)
                        st.session_state.pop("confirm_remove_saved_id", None)
                        st.toast("Paper removed from your library.")
                        st.rerun()
                    except Exception:
                        st.error("Paper could not be removed. Please try again.")
                if confirm_columns[1].button(
                    "Cancel", key=f"cancel-remove-{saved_id}"
                ):
                    st.session_state.pop("confirm_remove_saved_id", None)
                    st.rerun()
