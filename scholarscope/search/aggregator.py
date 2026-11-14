"""Query search providers concurrently, merge duplicates, and sort results."""

import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from search import arxiv_api, openalex, semantic_scholar
from search.common import SearchError, normalize_doi


_SOURCES = {
    "openalex": openalex.search,
    "arxiv": arxiv_api.search,
    "semantic_scholar": semantic_scholar.search,
}
_PRIORITY = {"openalex": 0, "semantic_scholar": 1, "arxiv": 2}


def _source_key(source: str) -> str:
    """Map UI source labels to canonical provider keys."""
    key = source.strip().lower().replace(" ", "_").replace("-", "_")
    if key == "semanticscholar":
        key = "semantic_scholar"
    return key


def _title_key(title: str) -> str:
    """Normalize titles for fallback duplicate matching."""
    return re.sub(r"[^a-z0-9]", "", (title or "").lower())


def _record_keys(paper: dict[str, Any]) -> set[str]:
    keys: set[str] = set()
    doi = normalize_doi(paper.get("doi"))
    title = _title_key(str(paper.get("title") or ""))
    if doi:
        keys.add(f"doi:{doi}")
    if title:
        keys.add(f"title:{title}")
    return keys


def _merge_records(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Merge duplicates while preserving the first occurrence's result position."""
    groups: list[dict[str, Any]] = []
    aliases: dict[str, int] = {}
    for incoming in records:
        matching = sorted(
            {aliases[key] for key in _record_keys(incoming) if key in aliases}
        )
        if not matching:
            groups.append(dict(incoming))
            index = len(groups) - 1
            for key in _record_keys(incoming):
                aliases[key] = index
            continue

        target_index = matching[0]
        current = groups[target_index]
        if _PRIORITY.get(incoming.get("source", ""), 99) < _PRIORITY.get(
            current.get("source", ""), 99
        ):
            base, other = dict(incoming), current
        else:
            base, other = current, incoming
        for key in ("abstract", "pdf_url", "doi", "venue", "landing_url"):
            if not base.get(key) and other.get(key):
                base[key] = other[key]
        groups[target_index] = base
        for key in _record_keys(base) | _record_keys(other):
            aliases[key] = target_index

        for duplicate_index in reversed(matching[1:]):
            duplicate = groups.pop(duplicate_index)
            for key in _record_keys(duplicate):
                aliases[key] = target_index
            for key in ("abstract", "pdf_url", "doi", "venue", "landing_url"):
                if not groups[target_index].get(key) and duplicate.get(key):
                    groups[target_index][key] = duplicate[key]
            for alias, index in list(aliases.items()):
                if index > duplicate_index:
                    aliases[alias] = index - 1
                elif index == duplicate_index:
                    aliases[alias] = target_index

        for alias, index in list(aliases.items()):
            if index == target_index:
                aliases[alias] = target_index
        for key in _record_keys(groups[target_index]):
            aliases[key] = target_index

    return groups


def _round_robin(
    results: dict[str, list[dict[str, Any]]], source_order: list[str]
) -> list[dict[str, Any]]:
    """Interleave each provider's results by rank."""
    records: list[dict[str, Any]] = []
    max_length = max((len(results.get(source, [])) for source in source_order), default=0)
    for rank in range(max_length):
        for source in source_order:
            papers = results.get(source, [])
            if rank < len(papers):
                records.append(papers[rank])
    return records


def _passes_filters(
    paper: dict[str, Any],
    year_from: int | None,
    year_to: int | None,
    open_access_only: bool,
) -> bool:
    year = paper.get("year")
    if year_from is not None and (year is None or year < year_from):
        return False
    if year_to is not None and (year is None or year > year_to):
        return False
    return not open_access_only or bool(paper.get("pdf_url"))


def search_papers(
    query: str,
    sources: list[str] | tuple[str, ...],
    limit_per_source: int = 20,
    year_from: int | None = None,
    year_to: int | None = None,
    open_access_only: bool = False,
    sort: str = "relevance",
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Search selected providers concurrently and return results plus source errors."""
    selected: list[str] = []
    errors: dict[str, str] = {}
    for source in sources:
        key = _source_key(source)
        if key not in _SOURCES:
            errors[source] = "Unknown search source."
        elif key not in selected:
            selected.append(key)

    results: dict[str, list[dict[str, Any]]] = {}
    futures = {}
    with ThreadPoolExecutor(max_workers=max(1, len(selected))) as executor:
        for source in selected:
            future = executor.submit(
                _SOURCES[source],
                query,
                limit_per_source,
                year_from,
                year_to,
                open_access_only,
            )
            futures[future] = source
        for future in as_completed(futures):
            source = futures[future]
            try:
                results[source] = future.result()
            except SearchError as error:
                errors[source] = error.message
            except Exception:
                errors[source] = f"{source} search failed. Please try again."

    ranked = _round_robin(results, selected)
    filtered = [
        paper
        for paper in ranked
        if _passes_filters(paper, year_from, year_to, open_access_only)
    ]
    papers = _merge_records(filtered)
    if sort == "citations":
        papers.sort(key=lambda paper: paper.get("citation_count") or 0, reverse=True)
    elif sort == "year":
        papers.sort(key=lambda paper: paper.get("year") or 0, reverse=True)
    return papers, errors
