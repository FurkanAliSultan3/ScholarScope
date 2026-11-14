"""Small Supabase database operations for ScholarScope."""

from datetime import datetime, timezone
from typing import Any


_INGEST_STATUSES = {"pending", "processing", "ready", "abstract_only", "failed"}


def log_search(
    client: Any,
    user_id: str,
    query: str,
    filters: dict[str, Any] | None = None,
    result_count: int = 0,
) -> dict[str, Any] | None:
    """Record a user's search and return the inserted row."""
    response = (
        client.table("search_history")
        .insert(
            {
                "user_id": user_id,
                "query": query,
                "filters": filters or {},
                "result_count": result_count,
            }
        )
        .execute()
    )
    return response.data[0] if response.data else None


def get_search_history(client: Any, limit: int = 20) -> list[dict[str, Any]]:
    """Return the current user's most recent search history."""
    response = (
        client.table("search_history")
        .select("*")
        .order("created_at", desc=True)
        .limit(limit)
        .execute()
    )
    return response.data or []


def upsert_papers(client: Any, papers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Upsert shared paper records and return database rows including their IDs."""
    if not papers:
        return []
    response = (
        client.table("papers")
        .upsert(papers, on_conflict="source,external_id")
        .select("*")
        .execute()
    )
    return response.data or []


def save_paper(
    client: Any,
    user_id: str,
    paper_id: str,
    notes: str | None = None,
    ingest_status: str = "pending",
) -> dict[str, Any] | None:
    """Save a paper to a user's library, updating its notes if already saved."""
    response = (
        client.table("saved_papers")
        .upsert(
            {
                "user_id": user_id,
                "paper_id": paper_id,
                "notes": notes,
                "ingest_status": ingest_status,
            },
            on_conflict="user_id,paper_id",
        )
        .execute()
    )
    return response.data[0] if response.data else None


def remove_saved_paper(client: Any, paper_id: str) -> None:
    """Remove a paper from the current user's library."""
    client.table("saved_papers").delete().eq("paper_id", paper_id).execute()


def get_saved_paper_ids(client: Any) -> set[str]:
    """Return IDs of papers saved by the current authenticated user."""
    response = client.table("saved_papers").select("paper_id").execute()
    return {
        str(row["paper_id"])
        for row in response.data or []
        if row.get("paper_id") is not None
    }


def update_notes(client: Any, saved_paper_id: str, notes: str) -> None:
    """Update notes on the current user's saved-paper row."""
    client.table("saved_papers").update({"notes": notes}).eq(
        "id", saved_paper_id
    ).execute()


def list_saved_papers(
    client: Any, limit: int | None = None
) -> list[dict[str, Any]]:
    """List saved-paper rows including their related paper record."""
    query = client.table("saved_papers").select("*, papers(*)").order(
        "saved_at", desc=True
    )
    if limit is not None:
        query = query.limit(limit)
    response = query.execute()
    return response.data or []


def set_ingest_status(client: Any, saved_paper_id: str, status: str) -> None:
    """Set a saved paper's ingestion status to one of the supported values."""
    if status not in _INGEST_STATUSES:
        raise ValueError(f"Unsupported ingestion status: {status}")
    client.table("saved_papers").update({"ingest_status": status}).eq(
        "id", saved_paper_id
    ).execute()


def insert_chunks(client: Any, chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Insert paper chunks in API-sized batches and return inserted rows."""
    if not chunks:
        return []
    rows: list[dict[str, Any]] = []
    for start in range(0, len(chunks), 50):
        response = (
            client.table("chunks")
            .insert(chunks[start : start + 50])
            .execute()
        )
        rows.extend(response.data or [])
    return rows


def get_chunk_count(client: Any, paper_id: str) -> int:
    """Return the number of indexed chunks for a shared paper."""
    response = (
        client.table("chunks")
        .select("id", count="exact", head=True)
        .eq("paper_id", paper_id)
        .execute()
    )
    return int(response.count or 0)


def delete_chunks(client: Any, paper_id: str) -> None:
    """Delete all indexed chunks for a shared paper."""
    client.table("chunks").delete().eq("paper_id", paper_id).execute()


def match_chunks(
    client: Any,
    query_embedding: list[float],
    paper_ids: list[str],
    k: int,
) -> list[dict[str, Any]]:
    """Find the most similar chunks from the selected papers."""
    if not paper_ids or k <= 0:
        return []
    response = client.rpc(
        "match_chunks",
        {
            "query_embedding": query_embedding,
            "match_count": k,
            "paper_ids": paper_ids,
        },
    ).execute()
    return response.data or []


def get_papers_by_ids(client: Any, ids: list[str]) -> list[dict[str, Any]]:
    """Return shared paper records for a list of IDs."""
    if not ids:
        return []
    response = client.table("papers").select("*").in_("id", ids).execute()
    return response.data or []


def create_chat_session(
    client: Any,
    user_id: str,
    title: str = "New chat",
    paper_ids: list[str] | None = None,
) -> dict[str, Any] | None:
    """Create a chat session associated with zero or more papers."""
    response = (
        client.table("chat_sessions")
        .insert(
            {
                "user_id": user_id,
                "title": title,
                "paper_ids": paper_ids or [],
            }
        )
        .execute()
    )
    return response.data[0] if response.data else None


def list_chat_sessions(client: Any, limit: int = 50) -> list[dict[str, Any]]:
    """List the current user's most recent chat sessions."""
    response = (
        client.table("chat_sessions")
        .select("*")
        .order("updated_at", desc=True)
        .limit(limit)
        .execute()
    )
    return response.data or []


def rename_chat_session(client: Any, session_id: str, title: str) -> None:
    """Rename one of the current user's chat sessions."""
    client.table("chat_sessions").update({"title": title.strip()}).eq(
        "id", session_id
    ).execute()


def delete_chat_session(client: Any, session_id: str) -> None:
    """Delete one of the current user's chat sessions and its messages."""
    client.table("chat_sessions").delete().eq("id", session_id).execute()


def update_session_papers(
    client: Any, session_id: str, paper_ids: list[str]
) -> None:
    """Replace the paper scope of one of the current user's chat sessions."""
    client.table("chat_sessions").update({"paper_ids": paper_ids}).eq(
        "id", session_id
    ).execute()


def touch_session(client: Any, session_id: str) -> None:
    """Update a chat session's activity timestamp."""
    client.table("chat_sessions").update(
        {"updated_at": datetime.now(timezone.utc).isoformat()}
    ).eq("id", session_id).execute()


def add_message(
    client: Any,
    session_id: str,
    user_id: str,
    role: str,
    content: str,
    citations: list[dict[str, Any]] | None = None,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Add a chat message with optional citations and structured metadata."""
    response = (
        client.table("chat_messages")
        .insert(
            {
                "session_id": session_id,
                "user_id": user_id,
                "role": role,
                "content": content,
                "citations": citations or [],
                "meta": meta or {},
            }
        )
        .execute()
    )
    return response.data[0] if response.data else None


def get_messages(client: Any, session_id: str) -> list[dict[str, Any]]:
    """Return messages in chronological order for a chat session."""
    response = (
        client.table("chat_messages")
        .select("*")
        .eq("session_id", session_id)
        .order("created_at")
        .execute()
    )
    return response.data or []


def add_workspace_item(
    client: Any,
    user_id: str,
    item_type: str,
    title: str,
    paper_ids: list[str],
    result: dict[str, Any],
    summary: str,
) -> dict[str, Any] | None:
    """Save a research operation to the current user's shared workspace."""
    response = (
        client.table("workspace_items")
        .insert(
            {
                "user_id": user_id,
                "type": item_type,
                "title": title,
                "paper_ids": paper_ids,
                "result": result,
                "summary": summary,
            }
        )
        .execute()
    )
    return response.data[0] if response.data else None


def list_workspace_items(
    client: Any, limit: int = 10
) -> list[dict[str, Any]]:
    """List recent workspace results visible to the authenticated user."""
    response = (
        client.table("workspace_items")
        .select("id,type,title,paper_ids,summary,created_at")
        .order("created_at", desc=True)
        .limit(limit)
        .execute()
    )
    return response.data or []


def get_workspace_item(client: Any, item_id: str) -> dict[str, Any] | None:
    """Read one workspace result visible to the authenticated user."""
    response = (
        client.table("workspace_items")
        .select("*")
        .eq("id", item_id)
        .limit(1)
        .execute()
    )
    return response.data[0] if response.data else None


def delete_workspace_item(client: Any, item_id: str) -> None:
    """Delete one of the current user's workspace results."""
    client.table("workspace_items").delete().eq("id", item_id).execute()


def get_processed_papers(client: Any) -> list[dict[str, Any]]:
    """List ready or abstract-only saved papers with their paper metadata."""
    response = (
        client.table("saved_papers")
        .select("id,paper_id,ingest_status,saved_at,papers(*)")
        .in_("ingest_status", ["ready", "abstract_only"])
        .order("saved_at", desc=True)
        .execute()
    )
    papers: list[dict[str, Any]] = []
    for row in response.data or []:
        related = row.get("papers") or {}
        if isinstance(related, list):
            related = related[0] if related else {}
        papers.append(
            {
                **related,
                "paper_id": str(row.get("paper_id") or ""),
                "saved_paper_id": str(row.get("id") or ""),
                "ingest_status": row.get("ingest_status"),
                "saved_at": row.get("saved_at"),
            }
        )
    return papers


def get_dashboard_stats(client: Any) -> dict[str, int]:
    """Return exact counts of searches, saved papers, and chat sessions."""
    stats: dict[str, int] = {}
    for key, table in (
        ("searches", "search_history"),
        ("saved_papers", "saved_papers"),
        ("chats", "chat_sessions"),
    ):
        response = (
            client.table(table)
            .select("id", count="exact", head=True)
            .execute()
        )
        stats[key] = int(response.count or 0)
    return stats
