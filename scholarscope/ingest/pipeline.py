"""Coordinate paper download, extraction, embedding, and database writes."""

import logging
import time
from collections.abc import Callable
from typing import Any

from core import db
from core.config import EMBEDDING_DIM
from core.llm import embed_texts
from ingest.chunker import chunk_pages, clean_text
from ingest.pdf_loader import download_pdf, extract_pages


_BATCH_SIZE = 50
_BATCH_DELAY_SECONDS = 1.0
_logger = logging.getLogger(__name__)
ProgressCallback = Callable[[int, int], None]
ErrorCallback = Callable[[str], None]


def _paper_data(paper: dict[str, Any]) -> dict[str, Any]:
    """Unwrap saved-paper rows returned with their related paper record."""
    data = paper.get("papers", paper)
    if isinstance(data, list):
        data = data[0] if data else {}
    return data if isinstance(data, dict) else paper


def _ids(paper: dict[str, Any], data: dict[str, Any]) -> tuple[str, str]:
    """Extract the saved row ID and shared paper ID."""
    paper_id = str(paper.get("paper_id") or data.get("id") or "")
    saved_id = str(
        paper.get("saved_paper_id")
        or paper.get("saved_id")
        or (paper.get("id") if paper.get("paper_id") else "")
    )
    return saved_id, paper_id


def _notify(progress_cb: ProgressCallback | None, done: int, total: int) -> None:
    """Report phase changes as (0, 0) and embedding progress as (done, total)."""
    if progress_cb is not None:
        progress_cb(done, total)


def _mark_failed(client: Any, saved_id: str) -> None:
    """Mark the user's saved-paper row as failed without masking the original error."""
    if not saved_id:
        return
    try:
        db.set_ingest_status(client, saved_id, "failed")
    except Exception as error:
        _logger.error(
            "Could not set saved paper status to failed (%s).",
            type(error).__name__,
        )


def ingest_paper(
    client: Any,
    paper: dict[str, Any],
    progress_cb: ProgressCallback | None = None,
    force: bool = False,
    error_cb: ErrorCallback | None = None,
) -> str:
    """Create and store page-aware embeddings; return the final ingest status.

    The callback receives (0, 0) at download/extraction stage transitions, then
    (embedded_count, total_chunks) after each embedding batch.
    """
    data = _paper_data(paper)
    saved_id, paper_id = _ids(paper, data)
    if not saved_id or not paper_id:
        _logger.error("Paper ingest failed: saved-paper or paper ID is missing.")
        return "failed"

    stage = "checking existing chunks"
    chunks_replaced = False
    try:
        existing_count = db.get_chunk_count(client, paper_id)
        if existing_count and not force:
            db.set_ingest_status(client, saved_id, "ready")
            return "ready"

        db.set_ingest_status(client, saved_id, "processing")
        stage = "downloading PDF"
        _notify(progress_cb, 0, 0)
        pdf_url = data.get("pdf_url")
        pdf_bytes = download_pdf(str(pdf_url)) if pdf_url else None

        stage = "extracting text"
        _notify(progress_cb, 0, 0)
        pages = extract_pages(pdf_bytes) if pdf_bytes else []
        chunks = chunk_pages(pages)
        final_status = "ready"
        if not chunks:
            title = str(data.get("title") or "").strip()
            abstract = str(data.get("abstract") or "").strip()
            content = clean_text(f"{title}\n\n{abstract}")
            if not abstract or not content:
                _logger.warning(
                    "Paper ingest failed for %s: no extractable text or abstract.",
                    paper_id,
                )
                _mark_failed(client, saved_id)
                return "failed"
            chunks = [
                {"chunk_index": 0, "page_number": 0, "content": content}
            ]
            final_status = "abstract_only"

        total = len(chunks)
        records: list[dict[str, Any]] = []
        for start in range(0, total, _BATCH_SIZE):
            batch = chunks[start : start + _BATCH_SIZE]
            stage = "creating embeddings"
            embeddings = embed_texts(
                [str(chunk["content"]) for chunk in batch],
                task_type="RETRIEVAL_DOCUMENT",
            )
            if len(embeddings) != len(batch) or any(
                len(embedding) != EMBEDDING_DIM for embedding in embeddings
            ):
                raise ValueError("Embedding response did not match chunk dimensions.")
            records.extend(
                {
                    "paper_id": paper_id,
                    "chunk_index": int(chunk["chunk_index"]),
                    "page_number": int(chunk["page_number"]),
                    "content": str(chunk["content"]),
                    "embedding": embedding,
                }
                for chunk, embedding in zip(batch, embeddings)
            )
            _notify(progress_cb, min(start + len(batch), total), total)
            if start + len(batch) < total:
                time.sleep(_BATCH_DELAY_SECONDS)

        stage = "inserting chunks"
        db.delete_chunks(client, paper_id)
        chunks_replaced = True
        db.insert_chunks(client, records)
        db.set_ingest_status(client, saved_id, final_status)
        return final_status
    except Exception as error:
        provider_status = getattr(error, "status_code", None)
        if provider_status is None:
            provider_status = getattr(error, "code", None)
        try:
            provider_status = int(provider_status)
        except (TypeError, ValueError):
            provider_status = "unknown"
        _logger.error(
            "Paper ingest failed for %s during %s (%s, provider status %s).",
            paper_id,
            stage,
            type(error).__name__,
            provider_status,
        )
        if error_cb is not None and provider_status == 429:
            error_cb(
                "Gemini rate limit/quota reached (HTTP 429). The PDF was parsed, "
                "but Gemini refused embeddings; wait for quota to reset, then retry."
            )
        if chunks_replaced:
            try:
                db.delete_chunks(client, paper_id)
            except Exception as cleanup_error:
                _logger.error(
                    "Could not clean up partial chunks for %s (%s).",
                    paper_id,
                    type(cleanup_error).__name__,
                )
        _mark_failed(client, saved_id)
        return "failed"


def ingest_many(
    client: Any,
    papers: list[dict[str, Any]],
    progress_cb: ProgressCallback | None = None,
) -> list[dict[str, str]]:
    """Process papers one at a time and return one status result per paper."""
    results: list[dict[str, str]] = []
    total = len(papers)
    for index, paper in enumerate(papers, start=1):
        data = _paper_data(paper)
        saved_id, paper_id = _ids(paper, data)
        try:
            status = ingest_paper(client, paper)
        except Exception as error:
            _logger.error(
                "Paper ingest failed for %s (%s).",
                paper_id or saved_id or "unknown",
                type(error).__name__,
            )
            _mark_failed(client, saved_id)
            status = "failed"
        results.append({"paper_id": paper_id, "status": status})
        if progress_cb is not None:
            progress_cb(index, total)
    return results
