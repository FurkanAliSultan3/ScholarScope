"""Chat with the research agent using page-cited paper evidence."""

import html
import re
from typing import Any

import streamlit as st

from agent.agent import AgentResult, run_agent
from agent.tools import AgentContext
from components.ui import render_sidebar, setup_page, status_badge
from core import db
from core.auth import require_login
from core.supabase_client import get_client


def _read(user: Any, key: str, default: Any = None) -> Any:
    """Read a field from a Supabase user object or dictionary."""
    if isinstance(user, dict):
        return user.get(key, default)
    return getattr(user, key, default)


def _words_title(question: str) -> str:
    """Make a short chat title from its first question without an LLM call."""
    words = re.findall(r"\S+", question.strip())
    return " ".join(words[:6]).strip(" .,!?;:") or "New chat"


def _render_evidence_badges(content: str) -> None:
    """Show answer-type badges for the labels used in an assistant answer."""
    badge_specs = (
        ("Source evidence", "#00E5FF"),
        ("AI synthesis", "#7C4DFF"),
        ("Hypothesis (needs human validation)", "#FFC857"),
    )
    badges = [
        f'<span style="display:inline-block;margin:0 .35rem .35rem 0;'
        f'padding:.2rem .55rem;border:1px solid {color};border-radius:999px;'
        f'color:{color};font-size:.75rem">{html.escape(label)}</span>'
        for label, color in badge_specs
        if label.lower() in content.lower()
    ]
    if badges:
        st.markdown("".join(badges), unsafe_allow_html=True)


def _source_lookup(citations: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Index the citations persisted with a chat message."""
    return {
        str(source.get("ref")): source
        for source in citations
        if source.get("ref")
    }


def _render_sources(citations: list[dict[str, Any]]) -> None:
    """Render the page-level sources attached to one assistant answer."""
    if not citations:
        return
    with st.expander("Sources"):
        for source in citations:
            ref = str(source.get("ref") or "")
            title = str(source.get("paper_title") or "Untitled paper")
            page = source.get("page")
            page_label = f"page {page}" if page not in (None, 0) else "abstract"
            st.markdown(f"**[{html.escape(ref)}] {html.escape(title)} — {page_label}**")
            snippet = " ".join(str(source.get("text") or "").split())
            st.text(snippet[:700])


def _render_verdict(
    result: dict[str, Any], citations: list[dict[str, Any]]
) -> None:
    """Render a structured theory test and its supporting evidence."""
    verdicts = {
        "supported": ("Supported", "success"),
        "partly_supported": ("Partly supported", "warning"),
        "contradicted": ("Contradicted", "error"),
        "insufficient_evidence": ("Insufficient evidence", "info"),
    }
    key = str(result.get("verdict") or "insufficient_evidence")
    label, message_type = verdicts.get(key, verdicts["insufficient_evidence"])
    with st.container(border=True):
        st.markdown(f"### {label}")
        st.caption(
            f"Confidence: {str(result.get('confidence') or 'low').capitalize()}"
        )
        if message_type == "success":
            st.success("The retrieved passages support the hypothesis.")
        elif message_type == "warning":
            st.warning("The retrieved passages provide partial support.")
        elif message_type == "error":
            st.error("The retrieved passages conflict with the hypothesis.")
        else:
            st.info("There is not enough evidence in the selected papers.")

        source_map = _source_lookup(citations)
        for field, heading in (
            ("supporting", "Supporting evidence"),
            ("opposing", "Opposing evidence"),
        ):
            st.markdown(f"**{heading}**")
            entries = result.get(field) or []
            if not isinstance(entries, list) or not entries:
                st.caption("No passages were returned.")
                continue
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                ref = str(entry.get("ref") or "")
                source = source_map.get(ref, {})
                title = str(source.get("paper_title") or "Selected paper")
                page = source.get("page")
                page_text = f", page {page}" if page not in (None, 0) else ""
                st.markdown(
                    f"**[{html.escape(ref)}] {html.escape(title)}{page_text}**"
                )
                st.text(str(entry.get("quote") or ""))
                if entry.get("why"):
                    st.text(str(entry["why"]))

        st.markdown("**Missing evidence**")
        st.text(str(result.get("missing_evidence") or "None specified."))
        st.markdown("**Suggested next experiment — Hypothesis**")
        st.text(str(result.get("suggested_experiment") or "None specified."))


def _render_message(message: dict[str, Any]) -> None:
    """Display one persisted user or assistant chat message."""
    role = str(message.get("role") or "")
    with st.chat_message("assistant" if role == "assistant" else "user"):
        content = str(message.get("content") or "")
        if role == "assistant":
            st.markdown(content)
            _render_evidence_badges(content)
            citations = message.get("citations") or []
            if isinstance(citations, list):
                _render_sources(citations)
            meta = message.get("meta") or {}
            if isinstance(meta, dict):
                structured = meta.get("structured")
                if isinstance(structured, dict) and "verdict" in structured:
                    _render_verdict(structured, citations)
                suggestions = meta.get("suggestions") or []
                if isinstance(suggestions, list) and suggestions:
                    cols = st.columns(min(len(suggestions), 3))
                    for index, suggestion in enumerate(suggestions[:3]):
                        with cols[index]:
                            st.text(str(suggestion))
                            selected = st.button(
                                "Ask this",
                                key=f"agent-suggestion-{message.get('id')}-{index}",
                            )
                        if selected:
                            st.session_state["agent_pending_question"] = str(suggestion)
                            st.rerun()
        else:
            st.text(content)


def _render_chat_list(
    client: Any, chats: list[dict[str, Any]], active_id: str | None
) -> None:
    """Render chat selection, rename, and confirmed-delete controls."""
    for chat in chats:
        session_id = str(chat.get("id") or "")
        title = str(chat.get("title") or "New chat")
        with st.container(border=True):
            st.text(title)
            if st.button(
                "Open chat",
                key=f"agent-open-chat-{session_id}",
                type="primary" if session_id == active_id else "secondary",
                use_container_width=True,
            ):
                st.session_state["agent_active_chat"] = session_id
                st.rerun()
            with st.popover(
                "Chat options",
                icon=":material/more_vert:",
                use_container_width=True,
            ):
                with st.form(f"agent-rename-form-{session_id}"):
                    new_title = st.text_input("Rename", value=title)
                    rename = st.form_submit_button("Save name")
                if rename and new_title.strip():
                    try:
                        db.rename_chat_session(client, session_id, new_title.strip())
                        st.rerun()
                    except Exception:
                        st.error("Chat could not be renamed. Please try again.")
                confirmed = st.checkbox(
                    "Confirm deletion", key=f"agent-confirm-delete-{session_id}"
                )
                if st.button(
                    "Delete chat",
                    key=f"agent-delete-chat-{session_id}",
                    disabled=not confirmed,
                ):
                    try:
                        db.delete_chat_session(client, session_id)
                        if active_id == session_id:
                            st.session_state.pop("agent_active_chat", None)
                        st.rerun()
                    except Exception:
                        st.error("Chat could not be deleted. Please try again.")


def _process_turn(
    client: Any,
    user_id: str,
    session: dict[str, Any],
    user_text: str,
    agent_text: str,
    scoped_papers: list[dict[str, Any]],
) -> None:
    """Persist a user turn, run the agent, and save its answer and evidence."""
    session_id = str(session["id"])
    current_title = str(session.get("title") or "New chat")
    if current_title == "New chat":
        db.rename_chat_session(client, session_id, _words_title(user_text))

    db.touch_session(client, session_id)
    db.add_message(client, session_id, user_id, "user", user_text)
    previous_messages = db.get_messages(client, session_id)
    history = [
        message
        for message in previous_messages
        if message.get("role") in {"user", "assistant"}
    ][:-1]

    workspace_summaries = db.list_workspace_items(client, limit=5)
    labelled_papers = [
        {**paper, "label": f"P{index}"}
        for index, paper in enumerate(scoped_papers, start=1)
    ]
    context = AgentContext(
        client=client,
        papers=labelled_papers,
        user_id=user_id,
        workspace_summaries=workspace_summaries,
    )
    with st.status("Preparing your research answer...", expanded=True) as status:
        def on_step(label: str) -> None:
            status.update(label=label)

        result: AgentResult = run_agent(
            context,
            history,
            agent_text,
            on_step=on_step,
        )
        status.update(label="Answer ready.", state="complete", expanded=False)

    db.touch_session(client, session_id)
    db.add_message(
        client,
        session_id,
        user_id,
        "assistant",
        result.answer,
        citations=result.sources,
        meta={
            "structured": result.structured,
            "tool_trace": result.tool_trace,
            "suggestions": result.suggestions,
        },
    )


setup_page("Agent Chat")
user = require_login()
render_sidebar()
st.title("Agent Chat")
st.caption("Ask questions grounded in your processed papers.")

try:
    client = get_client()
    user_id = str(_read(user, "id") or "")
    if not user_id:
        raise ValueError("Missing authenticated user.")
    processed_papers = db.get_processed_papers(client)
    chats = db.list_chat_sessions(client)
except Exception:
    st.error("Your research chats could not be loaded. Please try again.")
    st.stop()

if not processed_papers:
    st.info("Process a saved paper to give the agent evidence to work with.")
    st.page_link("pages/3_Library.py", label="Open your Library")
    st.stop()

paper_by_id = {str(paper.get("paper_id")): paper for paper in processed_papers}
prefill_chat = st.session_state.pop("prefill_chat", None)
if isinstance(prefill_chat, dict):
    requested_ids = prefill_chat.get("paper_ids") or []
    selected_ids = [
        str(paper_id)
        for paper_id in requested_ids
        if str(paper_id) in paper_by_id
    ] if isinstance(requested_ids, list) else []
    question = str(prefill_chat.get("question") or "").strip()
    if selected_ids:
        try:
            new_chat = db.create_chat_session(
                client,
                user_id,
                paper_ids=selected_ids,
            )
            if new_chat and new_chat.get("id"):
                st.session_state["agent_active_chat"] = str(new_chat["id"])
                if question:
                    st.session_state["agent_pending_question"] = question
                st.rerun()
            st.error("A chat could not be created for this Workspace request.")
        except Exception:
            st.error("A chat could not be created for this Workspace request.")
    else:
        st.warning("The selected paper is no longer available for Agent Chat.")

active_id = st.session_state.get("agent_active_chat")
active_id = str(active_id) if active_id else None
chat_by_id = {str(chat.get("id")): chat for chat in chats}
open_chat_id = st.session_state.pop("open_chat_id", None)
if open_chat_id:
    requested_chat_id = str(open_chat_id)
    if requested_chat_id in chat_by_id:
        active_id = requested_chat_id
        st.session_state["agent_active_chat"] = active_id
    else:
        st.warning("That chat is no longer available.")
active_chat = chat_by_id.get(active_id or "")

left, right = st.columns([1, 3], gap="large")
with left:
    if st.button("+ New chat", type="primary", use_container_width=True):
        try:
            new_chat = db.create_chat_session(client, user_id)
            if new_chat and new_chat.get("id"):
                st.session_state["agent_active_chat"] = str(new_chat["id"])
                st.rerun()
            st.error("A new chat could not be created.")
        except Exception:
            st.error("A new chat could not be created. Please try again.")

    st.markdown("#### Recent chats")
    _render_chat_list(client, chats, active_id)
    st.divider()
    st.markdown("#### Your papers")
    for paper in processed_papers:
        paper_id = str(paper.get("paper_id") or "")
        title = str(paper.get("title") or "Untitled paper")
        st.text(title)
        if st.button(
            "Start chat with paper",
            key=f"agent-paper-chat-{paper_id}",
            use_container_width=True,
        ):
            try:
                new_chat = db.create_chat_session(
                    client,
                    user_id,
                    title="New chat",
                    paper_ids=[paper_id],
                )
                if new_chat and new_chat.get("id"):
                    st.session_state["agent_active_chat"] = str(new_chat["id"])
                    st.rerun()
            except Exception:
                st.error("A paper chat could not be started. Please try again.")
        status_badge(str(paper.get("ingest_status") or "abstract_only"))

with right:
    if active_chat is None:
        st.info("Choose a recent chat or start a new one.")
        st.stop()

    st.markdown(f"### {html.escape(str(active_chat.get('title') or 'New chat'))}")
    session_id = str(active_chat["id"])
    paper_ids = [
        str(paper_id)
        for paper_id in (active_chat.get("paper_ids") or [])
        if str(paper_id) in paper_by_id
    ]
    scope_key = f"agent-scope-{session_id}"
    if scope_key not in st.session_state:
        st.session_state[scope_key] = paper_ids
    scope_ids = st.multiselect(
        "Papers in this chat",
        options=list(paper_by_id),
        format_func=lambda paper_id: html.escape(
            str(paper_by_id[paper_id].get("title") or "Untitled paper")
        ),
        key=scope_key,
    )
    if scope_ids != paper_ids:
        try:
            db.update_session_papers(client, session_id, scope_ids)
            active_chat["paper_ids"] = scope_ids
            st.rerun()
        except Exception:
            st.error("The paper scope could not be updated.")

    selected_papers = [
        paper_by_id[paper_id]
        for paper_id in scope_ids
        if paper_id in paper_by_id
    ]
    if selected_papers:
        st.caption(f"Grounding answers in {len(selected_papers)} selected paper(s).")
    else:
        st.caption("No papers selected. Choose papers above to ground answers.")

    with st.expander("Papers in this chat"):
        for index, paper in enumerate(selected_papers, start=1):
            title = str(paper.get("title") or "Untitled paper")
            st.text(f"P{index} · {title}")
            status_badge(str(paper.get("ingest_status") or "abstract_only"))

    messages = db.get_messages(client, session_id)
    for message in messages:
        _render_message(message)

    if not messages:
        st.markdown("**Start with a question**")
        starter_questions = (
            "Summarize each paper",
            "Explain the methods",
            "What are the limitations?",
        )
        starter_cols = st.columns(3)
        for index, question in enumerate(starter_questions):
            if starter_cols[index].button(
                question, key=f"agent-starter-{session_id}-{index}"
            ):
                st.session_state["agent_pending_question"] = question
                st.rerun()

    mode = st.radio(
        "Mode",
        ["Ask", "Test my theory"],
        horizontal=True,
        key=f"agent-mode-{session_id}",
        label_visibility="collapsed",
    )
    submitted_user_text: str | None = None
    submitted_agent_text = ""
    if mode == "Test my theory":
        with st.form(f"agent-theory-form-{session_id}"):
            hypothesis = st.text_area(
                "What do you think is true?",
                placeholder="State a testable research hypothesis...",
            )
            test_submitted = st.form_submit_button(
                "Test theory", type="primary"
            )
        if test_submitted:
            if hypothesis.strip():
                submitted_user_text = f"Test my theory: {hypothesis.strip()}"
                submitted_agent_text = (
                    "Use evaluate_hypothesis to test this claim against the "
                    "selected papers. Do not answer from memory. Hypothesis: "
                    + hypothesis.strip()
                )
            else:
                st.warning("Enter a hypothesis to test.")
    else:
        chat_input = st.chat_input("Ask about the selected papers...")
        if chat_input and chat_input.strip():
            submitted_user_text = chat_input.strip()
            submitted_agent_text = submitted_user_text

    pending_question = st.session_state.pop("agent_pending_question", None)
    if pending_question and mode == "Ask":
        submitted_user_text = str(pending_question)
        submitted_agent_text = str(pending_question)

    if submitted_user_text:
        try:
            _process_turn(
                client,
                user_id,
                active_chat,
                submitted_user_text,
                submitted_agent_text,
                selected_papers,
            )
            st.rerun()
        except Exception:
            st.error("Your message could not be processed. Please try again.")
