"""Tool declarations and implementations available to the research assistant."""

import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from google.genai import types

from core import db
from core.config import SIMILARITY_THRESHOLD
from core.llm import embed_texts, generate_json
from search.aggregator import search_papers


@dataclass
class AgentContext:
    """Per-turn paper scope and stable passage references for the agent tools."""

    client: Any
    papers: list[dict[str, Any]]
    user_id: str = ""
    workspace_summaries: list[dict[str, Any]] = field(default_factory=list)
    ref_registry: dict[str, str] = field(default_factory=dict)
    sources: dict[str, dict[str, Any]] = field(default_factory=dict)


def _papers_by_label(ctx: AgentContext) -> dict[str, dict[str, Any]]:
    """Index the selected papers by their P1..Pn label."""
    return {
        str(paper.get("label")): paper
        for paper in ctx.papers
        if paper.get("label")
    }


def _selected_papers(
    ctx: AgentContext, labels: list[str] | None
) -> list[dict[str, Any]]:
    """Resolve labels against this turn's allowed paper scope."""
    indexed = _papers_by_label(ctx)
    if labels is None:
        return list(indexed.values())
    return [indexed[label] for label in labels if label in indexed]


def _register_passage(
    ctx: AgentContext, row: dict[str, Any], labels: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    """Assign a stable citation ref and normalize a retrieved chunk."""
    paper_id = str(row.get("paper_id") or "")
    paper = next(
        (item for item in labels.values() if str(item.get("paper_id")) == paper_id),
        {},
    )
    chunk_id = str(row.get("id") or "")
    if not chunk_id:
        identity = "\0".join(
            (paper_id, str(row.get("page_number")), str(row.get("content") or ""))
        )
        chunk_id = hashlib.sha256(identity.encode("utf-8")).hexdigest()
    ref = ctx.ref_registry.get(chunk_id)
    if ref is None:
        ref = f"S{len(ctx.ref_registry) + 1}"
        ctx.ref_registry[chunk_id] = ref
    passage = {
        "ref": ref,
        "paper_label": str(paper.get("label") or ""),
        "paper_title": str(paper.get("title") or "Untitled paper"),
        "page": row.get("page_number"),
        "text": str(row.get("content") or ""),
        "similarity": float(row.get("similarity") or 0),
    }
    ctx.sources[ref] = passage
    return passage


def _retrieve_for_scope(
    ctx: AgentContext,
    query: str,
    papers: list[dict[str, Any]],
    top_k: int,
    per_paper: bool = False,
) -> list[dict[str, Any]]:
    """Embed a query once and retrieve relevant chunks from the given scope."""
    if not papers or not query.strip():
        return []
    embeddings = embed_texts([query.strip()], task_type="RETRIEVAL_QUERY")
    if not embeddings:
        return []
    return _retrieve_embedding(ctx, embeddings[0], papers, top_k, per_paper)


def _retrieve_embedding(
    ctx: AgentContext,
    embedding: list[float],
    papers: list[dict[str, Any]],
    top_k: int,
    per_paper: bool = False,
) -> list[dict[str, Any]]:
    """Retrieve and register chunks for an already embedded query."""
    labels = {
        str(paper.get("label")): paper
        for paper in papers
        if paper.get("label")
    }
    rows: list[dict[str, Any]] = []
    if per_paper:
        for paper in papers:
            paper_id = str(paper.get("paper_id") or "")
            if paper_id:
                rows.extend(
                    db.match_chunks(ctx.client, embedding, [paper_id], top_k)
                )
    else:
        paper_ids = [
            str(paper.get("paper_id"))
            for paper in papers
            if paper.get("paper_id")
        ]
        rows = db.match_chunks(ctx.client, embedding, paper_ids, top_k)

    passages: list[dict[str, Any]] = []
    seen_refs: set[str] = set()
    for row in rows:
        try:
            similarity = float(row.get("similarity") or 0)
        except (TypeError, ValueError):
            continue
        if similarity < SIMILARITY_THRESHOLD:
            continue
        passage = _register_passage(ctx, row, labels)
        if passage["ref"] not in seen_refs:
            passages.append(passage)
            seen_refs.add(passage["ref"])
    passages.sort(key=lambda item: item["similarity"], reverse=True)
    return passages


def _valid_ref(ref: Any, ctx: AgentContext) -> str:
    """Return a known source ref, or an empty string for unknown model output."""
    value = str(ref or "")
    return value if value in ctx.sources else ""


def _clean_refs(value: Any, ctx: AgentContext) -> Any:
    """Remove citation tokens not registered in this agent turn."""
    if isinstance(value, str):
        return re.sub(
            r"\[S\d+\]",
            lambda match: match.group(0)
            if match.group(0)[1:-1] in ctx.sources
            else "",
            value,
        )
    if isinstance(value, list):
        return [_clean_refs(item, ctx) for item in value]
    if isinstance(value, dict):
        return {key: _clean_refs(item, ctx) for key, item in value.items()}
    return value


def _paper_ids(papers: list[dict[str, Any]]) -> list[str]:
    """Return the database IDs for selected papers."""
    return [
        str(paper["paper_id"])
        for paper in papers
        if paper.get("paper_id")
    ]


def build_tools(ctx: AgentContext) -> dict[str, Callable[..., Any]]:
    """Create the tool implementations bound to one user and chat scope."""

    def retrieve_passages(
        query: str,
        paper_labels: list[str] | None = None,
        top_k: int = 6,
    ) -> list[dict[str, Any]] | str:
        """Find relevant passages in selected paper chunks with page references."""
        selected = _selected_papers(ctx, paper_labels)
        passages = _retrieve_for_scope(
            ctx, query, selected, max(1, min(int(top_k), 12))
        )
        return passages or "No relevant passages were found in the selected papers."

    def get_paper_info(paper_label: str) -> dict[str, Any] | str:
        """Return basic metadata and availability for one selected paper."""
        paper = _papers_by_label(ctx).get(paper_label)
        if paper is None:
            return "That paper label is not in the current chat scope."
        return {
            "label": paper_label,
            "title": paper.get("title"),
            "authors": paper.get("authors") or [],
            "year": paper.get("year"),
            "venue": paper.get("venue"),
            "abstract": str(paper.get("abstract") or "")[:1600],
            "availability": (
                "full text"
                if paper.get("ingest_status") == "ready"
                else "abstract only"
            ),
        }

    def compare_papers(
        paper_labels: list[str],
        aspects: list[str] | None = None,
    ) -> dict[str, Any]:
        """Compare selected papers using retrieved evidence for each aspect."""
        selected = _selected_papers(ctx, paper_labels[:4])
        if len(selected) < 2:
            return {"error": "Select at least two papers in this chat to compare."}
        requested_aspects = [
            str(aspect).strip()[:100]
            for aspect in (
                aspects
                or ["objective", "method", "dataset", "results", "limitations"]
            )
            if str(aspect).strip()
        ][:6]
        evidence: dict[str, dict[str, str]] = {}
        queries = [
            f"{aspect} described in the selected research papers"
            for aspect in requested_aspects
        ]
        embeddings = embed_texts(queries, task_type="RETRIEVAL_QUERY")
        for aspect, embedding in zip(requested_aspects, embeddings):
            passages = _retrieve_embedding(
                ctx,
                embedding,
                selected,
                top_k=2,
                per_paper=True,
            )
            by_label: dict[str, list[str]] = {
                str(paper["label"]): [] for paper in selected
            }
            for passage in passages:
                label = passage["paper_label"]
                if label in by_label:
                    by_label[label].append(
                        f'[{passage["ref"]}] {passage["text"][:1000]}'
                    )
            evidence[aspect] = {
                label: "\n".join(texts) if texts else "No relevant passage found."
                for label, texts in by_label.items()
            }

        prompt = (
            "Compare the papers ONLY from the evidence below. Return JSON with "
            "keys aspects (list of {aspect, per_paper}), similarities, "
            "differences, contradictions. Cite claims with only the supplied "
            "[S#] references. If evidence is missing, say so; do not infer "
            "details absent from the passages.\n"
            f"Papers: {json.dumps([{key: paper.get(key) for key in ('label', 'title')} for paper in selected])}\n"
            f"Evidence: {json.dumps(evidence, ensure_ascii=True)}"
        )
        result = generate_json(prompt)
        if not isinstance(result, dict):
            result = {
                "aspects": [],
                "similarities": [],
                "differences": [],
                "contradictions": [],
                "note": "The comparison could not be structured from the available evidence.",
            }
        result = _clean_refs(result, ctx)
        db.add_workspace_item(
            ctx.client,
            ctx.user_id,
            "compare",
            "Paper comparison",
            _paper_ids(selected),
            result,
            f"Compared {len(selected)} papers across {len(requested_aspects)} aspects.",
        )
        return result

    def evaluate_hypothesis(
        hypothesis: str,
        paper_labels: list[str] | None = None,
    ) -> dict[str, Any]:
        """Evaluate a theory against retrieved passages and save its result."""
        selected = _selected_papers(ctx, paper_labels)
        passages = _retrieve_for_scope(
            ctx, hypothesis, selected, top_k=8
        )
        evidence = [
            {
                "ref": item["ref"],
                "paper_title": item["paper_title"],
                "page": item["page"],
                "text": item["text"][:1800],
            }
            for item in passages
        ]
        prompt = (
            "Evaluate the hypothesis ONLY against the supplied passages. Return "
            "JSON with verdict (supported|partly_supported|contradicted|"
            "insufficient_evidence), confidence (low|medium|high), supporting "
            "and opposing arrays of {ref, quote, why}, missing_evidence, and "
            "suggested_experiment. Use only supplied refs; every quote must be "
            "verbatim and at most 25 words. Mark the experiment as a hypothesis. "
            "If evidence is weak or absent, use insufficient_evidence and low "
            "confidence.\n"
            f"Hypothesis: {hypothesis[:1200]}\n"
            f"Passages: {json.dumps(evidence, ensure_ascii=True)}"
        )
        raw_result = generate_json(prompt)
        allowed_verdicts = {
            "supported",
            "partly_supported",
            "contradicted",
            "insufficient_evidence",
        }
        allowed_confidence = {"low", "medium", "high"}
        result = raw_result if isinstance(raw_result, dict) else {}
        verdict = str(result.get("verdict") or "insufficient_evidence")
        confidence = str(result.get("confidence") or "low")
        experiment = str(
            result.get("suggested_experiment")
            or "collect more relevant evidence before testing."
        )
        if not experiment.lower().startswith("hypothesis"):
            experiment = f"Hypothesis: {experiment}"
        normalized: dict[str, Any] = {
            "verdict": (
                verdict if verdict in allowed_verdicts else "insufficient_evidence"
            ),
            "confidence": confidence if confidence in allowed_confidence else "low",
            "supporting": [],
            "opposing": [],
            "missing_evidence": str(
                result.get("missing_evidence")
                or "Not enough evidence was retrieved."
            ),
            "suggested_experiment": experiment,
        }
        for section in ("supporting", "opposing"):
            items = result.get(section)
            if not isinstance(items, list):
                continue
            for item in items:
                if not isinstance(item, dict):
                    continue
                ref = _valid_ref(item.get("ref"), ctx)
                if not ref:
                    continue
                quote = " ".join(str(item.get("quote") or "").split())
                source_text = " ".join(ctx.sources[ref]["text"].split())
                if quote and quote.casefold() not in source_text.casefold():
                    continue
                normalized[section].append(
                    {
                        "ref": ref,
                        "quote": " ".join(quote.split()[:25]),
                        "why": _clean_refs(str(item.get("why") or ""), ctx),
                    }
                )
        if not passages:
            normalized["verdict"] = "insufficient_evidence"
            normalized["confidence"] = "low"
            normalized["missing_evidence"] = (
                "No relevant passages were found in the selected papers."
            )
        db.add_workspace_item(
            ctx.client,
            ctx.user_id,
            "theory",
            f"Theory test: {' '.join(hypothesis.split())[:80]}",
            _paper_ids(selected),
            normalized,
            f"Theory test verdict: {normalized['verdict'].replace('_', ' ')}.",
        )
        return normalized

    def list_workspace_results() -> list[dict[str, Any]]:
        """List recent saved comparisons, theory tests, and workspace results."""
        return [
            {
                key: item.get(key)
                for key in ("id", "type", "title", "summary")
            }
            for item in db.list_workspace_items(ctx.client, limit=10)
        ]

    def get_workspace_result(item_id: str) -> dict[str, Any] | str:
        """Read one saved workspace result by its item ID."""
        result = db.get_workspace_item(ctx.client, item_id)
        return result or "No workspace result with that ID is available."

    def search_new_papers(query: str) -> list[dict[str, Any]] | str:
        """Find new papers and mark them as not read yet and not citable."""
        papers, errors = search_papers(
            query=query[:300],
            sources=["openalex", "arxiv", "semantic_scholar"],
            limit_per_source=5,
            sort="relevance",
        )
        results = [
            {
                "title": paper.get("title"),
                "authors": paper.get("authors") or [],
                "year": paper.get("year"),
                "doi_or_link": paper.get("doi") or paper.get("landing_url"),
                "status": "not read yet, not citable",
            }
            for paper in papers[:5]
        ]
        if errors and not results:
            return "Search was unavailable: " + "; ".join(errors.values())
        return results or (
            "No new papers were found. These results would not be citable "
            "until processed."
        )

    return {
        "retrieve_passages": retrieve_passages,
        "get_paper_info": get_paper_info,
        "compare_papers": compare_papers,
        "evaluate_hypothesis": evaluate_hypothesis,
        "list_workspace_results": list_workspace_results,
        "get_workspace_result": get_workspace_result,
        "search_new_papers": search_new_papers,
    }


def get_tool_declarations() -> list[types.FunctionDeclaration]:
    """Return Gemini JSON-schema declarations for manual function calling."""
    string_array = {"type": "array", "items": {"type": "string"}}
    definitions: list[tuple[str, str, dict[str, Any], list[str]]] = [
        (
            "retrieve_passages",
            "Retrieve page-level evidence from the selected papers.",
            {
                "query": {"type": "string"},
                "paper_labels": string_array,
                "top_k": {"type": "integer"},
            },
            ["query"],
        ),
        (
            "get_paper_info",
            "Get basic metadata and full-text availability for a selected paper label.",
            {"paper_label": {"type": "string"}},
            ["paper_label"],
        ),
        (
            "compare_papers",
            "Compare two or more selected papers using retrieved evidence.",
            {
                "paper_labels": string_array,
                "aspects": string_array,
            },
            ["paper_labels"],
        ),
        (
            "evaluate_hypothesis",
            "Test a research hypothesis against retrieved passages.",
            {
                "hypothesis": {"type": "string"},
                "paper_labels": string_array,
            },
            ["hypothesis"],
        ),
        (
            "list_workspace_results",
            "List recent saved workspace operations.",
            {},
            [],
        ),
        (
            "get_workspace_result",
            "Read a complete saved workspace result by ID.",
            {"item_id": {"type": "string"}},
            ["item_id"],
        ),
        (
            "search_new_papers",
            "Search new papers and return results marked not read yet and not citable.",
            {"query": {"type": "string"}},
            ["query"],
        ),
    ]
    return [
        types.FunctionDeclaration(
            name=name,
            description=description,
            parameters_json_schema={
                "type": "object",
                "properties": properties,
                "required": required,
            },
        )
        for name, description, properties, required in definitions
    ]
