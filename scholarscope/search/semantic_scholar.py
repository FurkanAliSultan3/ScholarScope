"""Search and normalize academic papers from Semantic Scholar."""

from typing import Any

from core.config import get_secret
from search.common import SearchError, get_response, normalize_doi, normalize_year


_URL = "https://api.semanticscholar.org/graph/v1/paper/search"
_FIELDS = (
    "title,abstract,year,authors,venue,citationCount,openAccessPdf,"
    "externalIds,url"
)


def _paper(item: dict[str, Any]) -> dict[str, Any]:
    external_ids = item.get("externalIds") or {}
    pdf = item.get("openAccessPdf") or {}
    paper_id = item.get("paperId") or external_ids.get("ArXiv") or external_ids.get("DOI")
    return {
        "source": "semantic_scholar",
        "external_id": str(paper_id or item.get("paperId") or ""),
        "doi": normalize_doi(external_ids.get("DOI")),
        "title": item.get("title") or "",
        "authors": [
            author.get("name", "")
            for author in item.get("authors") or []
            if author.get("name")
        ],
        "abstract": item.get("abstract"),
        "year": normalize_year(item.get("year")),
        "venue": item.get("venue"),
        "citation_count": normalize_year(item.get("citationCount")) or 0,
        "pdf_url": pdf.get("url"),
        "landing_url": item.get("url"),
        "referenced_works": [],
        "raw": {},
    }


def search(
    query: str,
    limit: int = 20,
    year_from: int | None = None,
    year_to: int | None = None,
    open_access_only: bool = False,
) -> list[dict[str, Any]]:
    """Search Semantic Scholar and apply filters the provider does not support."""
    api_key = get_secret("SEMANTIC_SCHOLAR_API_KEY")
    headers = {"x-api-key": str(api_key)} if api_key else None
    response = get_response(
        "semantic_scholar",
        _URL,
        params={
            "query": query,
            "limit": max(1, min(int(limit), 100)),
            "fields": _FIELDS,
        },
        headers=headers,
    )
    try:
        items = response.json().get("data") or []
        papers = [_paper(item) for item in items if isinstance(item, dict)]
    except (ValueError, AttributeError, TypeError, KeyError) as error:
        raise SearchError(
            "semantic_scholar", "Semantic Scholar returned unreadable search results."
        ) from error

    return [
        paper
        for paper in papers
        if (year_from is None or (paper["year"] is not None and paper["year"] >= year_from))
        and (year_to is None or (paper["year"] is not None and paper["year"] <= year_to))
        and (not open_access_only or bool(paper["pdf_url"]))
    ]
