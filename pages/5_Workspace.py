"""Explore paper concepts, compare and merge papers, and revisit saved results."""

import html
from typing import Any

import pandas as pd
import streamlit as st

from agent.tools import AgentContext, build_tools
from components.ui import render_sidebar, setup_page, status_badge
from core import db
from core.auth import require_login
from core.export import to_markdown
from core.supabase_client import get_client
from graph.builder import CATEGORY_LABELS, build_compare_graph, build_hub_graph
from graph.extractor import extract_paper_concepts
from graph.render import render_graph


_CATEGORY_ORDER = ("methods", "datasets", "findings", "limitations", "topics")


def _read(user: Any, key: str) -> Any:
    """Read an identifier from a dictionary or Supabase user object."""
    return user.get(key) if isinstance(user, dict) else getattr(user, key, None)


def _is_quota_error(error: Exception) -> bool:
    """Identify Gemini rate-limit errors without exposing provider details."""
    status = getattr(error, "status_code", None) or getattr(error, "code", None)
    message = str(error).lower()
    return str(status) == "429" or "resource_exhausted" in message or "429" in message


def _show_operation_error(error: Exception, action: str) -> None:
    """Show a safe, actionable error for Workspace operations."""
    if _is_quota_error(error):
        st.warning("Gemini quota is temporarily limited. Please wait a minute and try again.")
    elif any(
        marker in str(getattr(error, "status_code", "") or getattr(error, "code", ""))
        or marker in str(error).lower()
        for marker in ("503", "504", "unavailable", "deadline_exceeded")
    ):
        st.warning("Gemini is temporarily unavailable. Please try this operation again shortly.")
    else:
        st.error(f"{action} could not be completed. Please try again.")


def _extract_concepts(client: Any, paper: dict[str, Any]) -> dict[str, Any]:
    """Extract concepts with visible progress and a friendly quota message."""
    with st.status("Mapping paper...", expanded=True) as status:
        concepts = extract_paper_concepts(client, paper)
        status.update(label="Paper map ready.", state="complete", expanded=False)
    if concepts.get("_quota_limited"):
        st.warning("Gemini quota is temporarily limited. Please wait a minute and try again.")
    elif concepts.get("_provider_unavailable"):
        st.warning("Gemini is temporarily unavailable. The map will stay available to retry.")
    elif not any(concepts.get(category) for category in CATEGORY_LABELS):
        if paper.get("ingest_status") == "abstract_only":
            st.info("No concepts were found in this paper's abstract. Process a full paper for a richer map.")
        else:
            st.info("No supported concepts were extracted from this paper.")
    return concepts


def _labelled_papers(papers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Assign the stable P1..Pn labels expected by agent tools."""
    return [
        {**paper, "label": f"P{index}"}
        for index, paper in enumerate(papers, start=1)
    ]


def _paper_names(
    paper_ids: list[str], paper_by_id: dict[str, dict[str, Any]]
) -> str:
    """Return readable titles for saved paper IDs."""
    return ", ".join(
        str(paper_by_id[paper_id].get("title") or "Untitled paper")
        for paper_id in paper_ids
        if paper_id in paper_by_id
    ) or "No papers attached"


def _render_concept_details(concepts: dict[str, Any]) -> None:
    """List concept evidence and page numbers under their category."""
    for category in _CATEGORY_ORDER:
        with st.expander(CATEGORY_LABELS[category]):
            items = concepts.get(category) or []
            if not items:
                st.caption("No supported concepts were extracted.")
                continue
            for item in items:
                st.markdown(f"**{html.escape(str(item.get('name') or 'Concept'))}**")
                st.text(str(item.get("evidence") or ""))
                if item.get("page") is not None:
                    st.caption(f"Page {item['page']}")


def _render_evidence(evidence: list[dict[str, Any]]) -> None:
    """Render saved page-level evidence without interpreting source text."""
    with st.expander("Evidence"):
        if not evidence:
            st.caption("No page-level passages were retrieved.")
        for source in evidence:
            ref = str(source.get("ref") or "")
            title = str(source.get("paper_title") or "Untitled paper")
            page = source.get("page")
            page_label = f"page {page}" if page not in (None, 0) else "abstract"
            st.markdown(f"**{html.escape(ref)} · {html.escape(title)} · {page_label}**")
            st.text(str(source.get("text") or ""))


def _render_compare_result(
    item: dict[str, Any], paper_by_id: dict[str, dict[str, Any]]
) -> None:
    """Render a persisted comparison without calling the model again."""
    result = item.get("result") or {}
    if not isinstance(result, dict):
        st.text(str(result))
        return
    note = str(result.get("note") or "").strip()
    if note:
        st.caption(note)
    graph = result.get("graph")
    if isinstance(graph, dict):
        render_graph(graph, mode="compare")
    aspects = result.get("aspects") or []
    if not isinstance(aspects, list):
        aspects = []
    columns = {
        f"P{index}": (
            f"P{index} · "
            + str(paper_by_id.get(paper_id, {}).get("title") or f"Paper {index}")
        )
        for index, paper_id in enumerate(item.get("paper_ids") or [], start=1)
    }
    rows: list[dict[str, str]] = []
    for aspect in aspects:
        if not isinstance(aspect, dict):
            continue
        values = aspect.get("per_paper") or {}
        if not isinstance(values, dict):
            values = {}
        row = {"Aspect": str(aspect.get("aspect") or "Aspect")}
        for label, title in columns.items():
            row[title] = str(values.get(label) or "No relevant passage found.")
        rows.append(row)
    if rows:
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
    for key, heading in (
        ("similarities", "Similarities"),
        ("differences", "Differences"),
        ("contradictions", "Contradictions"),
    ):
        st.markdown(f"#### {heading}")
        entries = result.get(key) or []
        if not isinstance(entries, list):
            entries = [entries]
        if not entries:
            st.caption(
                "Not generated; review the per-paper evidence above."
                if note
                else "None identified from the available evidence."
            )
        for entry in entries:
            st.text(str(entry))
    evidence = result.get("evidence") or []
    _render_evidence(evidence if isinstance(evidence, list) else [])


def _render_merge_result(item: dict[str, Any]) -> None:
    """Render a saved merged brief and its supporting evidence."""
    result = item.get("result") or {}
    if not isinstance(result, dict):
        st.text(str(result))
        return
    with st.container(border=True):
        st.markdown(f"### {html.escape(str(result.get('title') or item.get('title') or 'Research brief'))}")
        synthesis = str(result.get("synthesis") or "")
        if synthesis:
            st.markdown(synthesis)
        for key, heading in (
            ("agreements", "Agreements"),
            ("open_questions", "Open questions — Hypothesis - needs human validation"),
        ):
            st.markdown(f"#### {heading}")
            entries = result.get(key) or []
            if not isinstance(entries, list):
                entries = [entries]
            if not entries:
                st.caption("None identified.")
            for entry in entries:
                st.text(str(entry))
    evidence = result.get("evidence") or []
    _render_evidence(evidence if isinstance(evidence, list) else [])


def _render_saved_item(
    item: dict[str, Any],
    paper_by_id: dict[str, dict[str, Any]],
) -> None:
    """Re-render a saved workspace operation from its stored result."""
    item_type = str(item.get("type") or "")
    if item_type == "hub":
        paper_ids = item.get("paper_ids") or []
        paper_id = str(paper_ids[0]) if paper_ids else ""
        paper = paper_by_id.get(paper_id) or {
            "paper_id": paper_id,
            "title": item.get("title") or "Untitled paper",
        }
        result = item.get("result") or {}
        concepts = result.get("concepts") or {} if isinstance(result, dict) else {}
        render_graph(build_hub_graph(paper, concepts), mode="hub")
        _render_concept_details(concepts)
    elif item_type == "compare":
        _render_compare_result(item, paper_by_id)
    elif item_type == "merge":
        _render_merge_result(item)
    else:
        st.json(item.get("result") or {})


setup_page("Workspace")
user = require_login()
render_sidebar()
st.title("Research workspace")
st.caption("Map evidence, compare papers, and build a shared research brief.")

try:
    client = get_client()
    user_id = str(_read(user, "id") or "")
    if not user_id:
        raise ValueError("The signed-in user has no ID.")
    processed_papers = db.get_processed_papers(client)
    chats = db.list_chat_sessions(client)
except Exception:
    st.error("Your workspace could not be loaded. Check your connection and try again.")
    st.stop()

if not processed_papers:
    st.info("Process a saved paper to start mapping and comparing research.")
    st.page_link("pages/3_Library.py", label="Open your Library")
    st.stop()

paper_by_id = {
    str(paper.get("paper_id") or ""): paper
    for paper in processed_papers
    if paper.get("paper_id")
}
paper_ids = list(paper_by_id)
if st.session_state.get("workspace_selected_paper_id") not in paper_by_id:
    st.session_state["workspace_selected_paper_id"] = paper_ids[0]
selected_ids = [
    value
    for value in st.session_state.get("workspace_selected_paper_ids", [])
    if value in paper_by_id
][:4]
for widget_key in ("workspace-compare-paper-ids", "workspace-merge-paper-ids"):
    current_ids = [
        value
        for value in st.session_state.get(widget_key, selected_ids)
        if value in paper_by_id
    ][:4]
    st.session_state[widget_key] = current_ids

left, main = st.columns([1, 3], gap="large")
with left:
    st.markdown("#### Papers")
    for paper_id, paper in paper_by_id.items():
        title = str(paper.get("title") or "Untitled paper")
        if st.button(
            title,
            key=f"workspace-paper-{paper_id}",
            type=(
                "primary"
                if st.session_state.get("workspace_selected_paper_id") == paper_id
                else "secondary"
            ),
            use_container_width=True,
        ):
            st.session_state["workspace_selected_paper_id"] = paper_id
            st.rerun()
        status_badge(str(paper.get("ingest_status") or "abstract_only"))

    st.divider()
    st.markdown("#### Chats")
    for chat in chats:
        chat_id = str(chat.get("id") or "")
        title = str(chat.get("title") or "New chat")
        if st.button(
            title,
            key=f"workspace-chat-{chat_id}",
            use_container_width=True,
        ):
            selected = [
                str(value)
                for value in (chat.get("paper_ids") or [])
                if str(value) in paper_by_id
            ]
            st.session_state["workspace_selected_paper_ids"] = selected
            st.session_state["workspace_selected_paper_id"] = (
                selected[0] if selected else paper_ids[0]
            )
            st.session_state["workspace-compare-paper-ids"] = selected[:4]
            st.session_state["workspace-merge-paper-ids"] = selected[:4]
            st.session_state["workspace_chat_id"] = chat_id
            st.rerun()

with main:
    paper_map_tab, compare_tab, merge_tab, history_tab = st.tabs(
        ["Paper map", "Compare", "Merge", "History"]
    )

    with paper_map_tab:
        selected_paper_id = st.session_state["workspace_selected_paper_id"]
        selected_paper = paper_by_id[selected_paper_id]
        st.markdown(f"### {html.escape(str(selected_paper.get('title') or 'Untitled paper'))}")
        concepts = _extract_concepts(client, selected_paper)
        graph = build_hub_graph(selected_paper, concepts)
        try:
            has_concepts = any(
                concepts.get(category) for category in CATEGORY_LABELS
            )
            if (
                has_concepts
                and not concepts.get("_quota_limited")
                and not concepts.get("_provider_unavailable")
            ):
                existing_hub = db.get_workspace_item_for_paper(
                    client, "hub", selected_paper_id
                )
                if existing_hub is None:
                    db.add_workspace_item(
                        client,
                        user_id,
                        "hub",
                        str(selected_paper.get("title") or "Paper map"),
                        [selected_paper_id],
                        {"concepts": concepts},
                        "Concept map for one processed paper.",
                    )
        except Exception as error:
            _show_operation_error(error, "Saving the paper map")
        render_graph(graph, mode="hub")
        _render_concept_details(concepts)
        if st.button(
            "Ask the agent about this paper",
            key=f"workspace-ask-paper-{selected_paper_id}",
            type="primary",
        ):
            st.session_state["prefill_chat"] = {
                "paper_ids": [selected_paper_id],
                "question": "Summarize this paper and explain its main findings.",
            }
            st.switch_page("pages/4_Agent_Chat.py")

    with compare_tab:
        compare_ids = st.multiselect(
            "Select 2 to 4 papers",
            options=paper_ids,
            format_func=lambda value: str(
                paper_by_id[value].get("title") or "Untitled paper"
            ),
            max_selections=4,
            key="workspace-compare-paper-ids",
        )
        if st.button(
            "Compare",
            key="workspace-compare-run",
            type="primary",
            disabled=not 2 <= len(compare_ids) <= 4,
        ):
            selected = _labelled_papers(
                [paper_by_id[value] for value in compare_ids]
            )
            concepts_by_paper: dict[str, dict[str, Any]] = {}
            for paper in selected:
                concepts_by_paper[str(paper["paper_id"])] = _extract_concepts(
                    client, paper
                )
            context = AgentContext(
                client=client,
                papers=selected,
                user_id=user_id,
            )
            try:
                with st.status("Comparing selected papers...", expanded=True) as status:
                    result = build_tools(context)["compare_papers"](
                        [str(paper["label"]) for paper in selected],
                        persist=False,
                    )
                    status.update(
                        label="Comparison ready.",
                        state="complete",
                        expanded=False,
                    )
                if result.get("error"):
                    st.warning(str(result["error"]))
                else:
                    graph = build_compare_graph(selected, concepts_by_paper)
                    result["graph"] = graph
                    result["evidence"] = list(context.sources.values())
                    item = {
                        "type": "compare",
                        "title": "Paper comparison",
                        "paper_ids": [str(paper["paper_id"]) for paper in selected],
                        "summary": f"Compared {len(selected)} papers using page-level evidence.",
                        "result": result,
                    }
                    db.add_workspace_item(
                        client,
                        user_id,
                        "compare",
                        item["title"],
                        item["paper_ids"],
                        result,
                        item["summary"],
                    )
                    st.session_state["workspace_last_compare"] = item
                    st.rerun()
            except Exception as error:
                _show_operation_error(error, "The comparison")

        last_compare = st.session_state.get("workspace_last_compare")
        if isinstance(last_compare, dict):
            _render_compare_result(last_compare, paper_by_id)
            st.download_button(
                "Export as Markdown",
                data=to_markdown(last_compare),
                file_name="paper-comparison.md",
                mime="text/markdown",
                key="workspace-compare-export",
            )

    with merge_tab:
        merge_ids = st.multiselect(
            "Select 2 to 4 papers",
            options=paper_ids,
            format_func=lambda value: str(
                paper_by_id[value].get("title") or "Untitled paper"
            ),
            max_selections=4,
            key="workspace-merge-paper-ids",
        )
        if st.button(
            "Merge into one brief",
            key="workspace-merge-run",
            type="primary",
            disabled=not 2 <= len(merge_ids) <= 4,
        ):
            selected = _labelled_papers([paper_by_id[value] for value in merge_ids])
            context = AgentContext(client=client, papers=selected, user_id=user_id)
            try:
                with st.status("Merging evidence from selected papers...", expanded=True) as status:
                    result = build_tools(context)["merge_papers"](
                        [str(paper["label"]) for paper in selected],
                        persist=False,
                    )
                    status.update(
                        label="Research brief ready.",
                        state="complete",
                        expanded=False,
                    )
                if result.get("error"):
                    st.warning(str(result["error"]))
                else:
                    item = {
                        "type": "merge",
                        "title": str(result.get("title") or "Merged research brief"),
                        "paper_ids": [str(paper["paper_id"]) for paper in selected],
                        "summary": f"Merged evidence from {len(selected)} papers.",
                        "result": result,
                    }
                    db.add_workspace_item(
                        client,
                        user_id,
                        "merge",
                        item["title"],
                        item["paper_ids"],
                        result,
                        item["summary"],
                    )
                    st.session_state["workspace_last_merge"] = item
                    st.rerun()
            except Exception as error:
                _show_operation_error(error, "The merge")

        last_merge = st.session_state.get("workspace_last_merge")
        if isinstance(last_merge, dict):
            _render_merge_result(last_merge)
            st.download_button(
                "Export as Markdown",
                data=to_markdown(last_merge),
                file_name="merged-research-brief.md",
                mime="text/markdown",
                key="workspace-merge-export",
            )

    with history_tab:
        st.caption("The agent can read these results in Agent Chat.")
        try:
            history = db.list_workspace_items(
                client, limit=100, include_result=True
            )
        except Exception as error:
            _show_operation_error(error, "Loading workspace history")
            history = []
        if not history:
            st.info("Workspace results will appear here after you map, compare, or merge papers.")
        for item in history:
            item_id = str(item.get("id") or "")
            item_type = str(item.get("type") or "result")
            icon = {
                "hub": "◉",
                "compare": "⇄",
                "merge": "✦",
                "theory": "◇",
                "gaps": "⌁",
            }.get(item_type, "•")
            with st.container(border=True):
                st.markdown(f"### {icon} {html.escape(str(item.get('title') or 'Research result'))}")
                st.caption(
                    f"{_paper_names(item.get('paper_ids') or [], paper_by_id)} · "
                    f"{str(item.get('created_at') or 'Time unavailable')}"
                )
                if item.get("summary"):
                    st.text(str(item["summary"]))
                actions = st.columns(3)
                if actions[0].button("Open", key=f"workspace-open-{item_id}"):
                    try:
                        opened = db.get_workspace_item(client, item_id)
                        if opened:
                            st.session_state["workspace_open_item"] = opened
                            st.rerun()
                        st.warning("That saved result is no longer available.")
                    except Exception as error:
                        _show_operation_error(error, "Opening the saved result")
                actions[1].download_button(
                    "Export",
                    data=to_markdown(item),
                    file_name=f"{item_type}-result.md",
                    mime="text/markdown",
                    key=f"workspace-export-{item_id}",
                )
                if actions[2].button("Delete", key=f"workspace-delete-{item_id}"):
                    try:
                        db.delete_workspace_item(client, item_id)
                        full_item = st.session_state.get("workspace_open_item")
                        if (
                            isinstance(full_item, dict)
                            and full_item.get("id") == item_id
                        ):
                            st.session_state.pop("workspace_open_item", None)
                        st.rerun()
                    except Exception as error:
                        _show_operation_error(error, "Deleting the saved result")
        open_item = st.session_state.get("workspace_open_item")
        if isinstance(open_item, dict):
            st.divider()
            st.markdown(f"### Open result: {html.escape(str(open_item.get('title') or 'Research result'))}")
            _render_saved_item(open_item, paper_by_id)
            st.download_button(
                "Export as Markdown",
                data=to_markdown(open_item),
                file_name=f"{str(open_item.get('type') or 'workspace')}-result.md",
                mime="text/markdown",
                key="workspace-open-export",
            )
