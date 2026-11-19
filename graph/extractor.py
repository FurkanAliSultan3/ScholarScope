"""Extract and cache concepts and relationships from papers."""

import json
import logging
import re
from typing import Any

from core import db
from core.llm import embed_texts, generate_json


_CATEGORIES = ("methods", "datasets", "findings", "limitations", "topics")
_QUERIES = (
    "methods and approach",
    "datasets and experiments",
    "results and findings",
    "limitations and future work",
)
_logger = logging.getLogger(__name__)


def _empty_concepts(
    quota_limited: bool = False, provider_unavailable: bool = False
) -> dict[str, Any]:
    """Return the expected empty concept structure."""
    empty: dict[str, Any] = {category: [] for category in _CATEGORIES}
    if quota_limited:
        empty["_quota_limited"] = True
    if provider_unavailable:
        empty["_provider_unavailable"] = True
    return empty


def _word_limit(value: Any, limit: int) -> str:
    """Normalize external model text and limit it to a fixed word count."""
    words = re.sub(r"\s+", " ", str(value or "")).strip().split()
    return " ".join(words[:limit])


def _normalize_concepts(value: Any) -> dict[str, Any]:
    """Validate generated concepts and enforce the requested output limits."""
    if not isinstance(value, dict):
        return _empty_concepts()
    concepts = _empty_concepts()
    for category in _CATEGORIES:
        items = value.get(category)
        if not isinstance(items, list):
            continue
        for item in items[:5]:
            if not isinstance(item, dict):
                continue
            name = _word_limit(item.get("name"), 4)
            evidence = _word_limit(item.get("evidence"), 25)
            if not name or not evidence:
                continue
            page = item.get("page")
            if isinstance(page, bool) or not isinstance(page, int):
                page = None
            concepts[category].append(
                {"name": name, "evidence": evidence, "page": page}
            )
    return concepts


def extract_paper_concepts(client: Any, paper: dict[str, Any]) -> dict[str, Any]:
    """Return cached or newly extracted paper concepts without raising errors."""
    empty = _empty_concepts()
    paper_id = str(paper.get("paper_id") or paper.get("id") or "")
    if not paper_id:
        return empty

    try:
        cached = db.get_paper_concepts(client, paper_id)
        if isinstance(cached, dict):
            return _normalize_concepts(cached)

        chunks = db.get_paper_chunks(client, paper_id, limit=3)
        passages: list[dict[str, Any]] = []
        seen: set[str] = set()

        def add_passage(row: dict[str, Any]) -> None:
            """Add a non-empty passage once, retaining its page metadata."""
            content = str(row.get("content") or "").strip()
            identity = str(row.get("id") or content)
            if content and identity not in seen:
                seen.add(identity)
                page = row.get("page_number")
                if isinstance(page, bool) or not isinstance(page, int):
                    page = None
                passages.append(
                    {
                        "text": content[:1600],
                        "page": page,
                    }
                )

        for chunk in chunks[:3]:
            add_passage(chunk)

        paper_id_list = [paper_id]
        if chunks:
            embeddings = embed_texts(_QUERIES, task_type="RETRIEVAL_QUERY")
            for embedding in embeddings[: len(_QUERIES)]:
                for row in db.match_chunks(client, embedding, paper_id_list, 2):
                    add_passage(row)

        abstract = str(paper.get("abstract") or "").strip()[:3000]
        prompt = (
            "Extract concepts from the supplied paper text only. Never invent "
            "methods, datasets, findings, limitations, topics, evidence, or page "
            "numbers. Return JSON with exactly these keys: methods, datasets, "
            "findings, limitations, topics. Each value is a list of at most 5 "
            "objects with name (at most 4 words), evidence (at most 25 words, "
            "paraphrased from the text), and page (integer or null). Use null "
            "for abstract evidence or when the page is unknown. Use empty lists "
            "when the text does not support a concept.\n"
            f"Paper title: {str(paper.get('title') or 'Untitled paper')[:300]}\n"
            f"Abstract: {abstract}\n"
            f"Passages: {json.dumps(passages, ensure_ascii=True)}"
        )
        generated = generate_json(prompt)
        if not isinstance(generated, dict):
            return empty
        concepts = _normalize_concepts(generated)
        db.save_paper_concepts(client, paper_id, concepts)
        return concepts
    except Exception as error:
        status = getattr(error, "status_code", None) or getattr(error, "code", None)
        quota_limited = str(status) == "429" or "429" in str(error)
        provider_unavailable = any(
            marker in str(status) or marker in str(error).lower()
            for marker in ("503", "504", "deadline_exceeded")
        )
        _logger.warning(
            "Paper concept extraction failed for %s (%s).",
            paper_id,
            type(error).__name__,
        )
        return _empty_concepts(
            quota_limited=quota_limited,
            provider_unavailable=provider_unavailable,
        )
