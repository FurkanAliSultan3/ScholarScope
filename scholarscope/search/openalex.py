"""Search and normalize scholarly works from OpenAlex."""

from typing import Any

from core.config import get_secret
from search.common import SearchError, get_response, normalize_doi, normalize_year


_URL = "https://api.openalex.org/works"
_SELECT = (
    "id,doi,title,publication_year,authorships,primary_location,"
    "cited_by_count,best_oa_location,open_access,referenced_works,"
    "abstract_inverted_index"
)


def _abstract(inverted_index: dict[str, list[int]] | None) -> str | None:
    """Reconstruct an abstract from OpenAlex's word-to-position mapping."""
    if not inverted_index:
        return None
    words: dict[int, str] = {}
    for word, positions in inverted_index.items():
        for position in positions:
            words[position] = word
    text = " ".join(words[index] for index in sorted(words))
    return text or None


def _paper(work: dict[str, Any]) -> dict[str, Any]:
    location = work.get("best_oa_location") or {}
    open_access = work.get("open_access") or {}
    primary = work.get("primary_location") or {}
    venue = (primary.get("source") or {}).get("display_name")
    authors = [
        author.get("author", {}).get("display_name", "")
        for author in work.get("authorships") or []
        if author.get("author", {}).get("display_name")
    ]
    return {
        "source": "openalex",
        "external_id": str(work.get("id") or "").rstrip("/").rsplit("/", 1)[-1],
        "doi": normalize_doi(work.get("doi")),
        "title": work.get("title") or "",
        "authors": authors,
        "abstract": _abstract(work.get("abstract_inverted_index")),
        "year": normalize_year(work.get("publication_year")),
        "venue": venue,
        "citation_count": normalize_year(work.get("cited_by_count")) or 0,
        "pdf_url": location.get("pdf_url") or open_access.get("oa_url"),
        "landing_url": work.get("id"),
        "referenced_works": work.get("referenced_works") or [],
        "raw": {"openalex_id": work.get("id")} if work.get("id") else {},
    }


def search(
    query: str,
    limit: int = 20,
    year_from: int | None = None,
    year_to: int | None = None,
    open_access_only: bool = False,
) -> list[dict[str, Any]]:
    """Search OpenAlex and return normalized paper records."""
    filters: list[str] = []
    if year_from is not None:
        filters.append(f"from_publication_date:{int(year_from)}-01-01")
    if year_to is not None:
        filters.append(f"to_publication_date:{int(year_to)}-12-31")
    if open_access_only:
        filters.append("is_oa:true")

    params: dict[str, Any] = {
        "search": query,
        "per_page": max(1, min(int(limit), 200)),
        "select": _SELECT,
    }
    if filters:
        params["filter"] = ",".join(filters)
    api_key = get_secret("OPENALEX_API_KEY")
    contact_email = get_secret("CONTACT_EMAIL")
    if api_key:
        params["api_key"] = api_key
    if contact_email:
        params["mailto"] = contact_email

    response = get_response("openalex", _URL, params=params)
    try:
        works = response.json().get("results") or []
        return [_paper(work) for work in works if isinstance(work, dict)]
    except (ValueError, AttributeError, TypeError, KeyError) as error:
        raise SearchError("openalex", "OpenAlex returned unreadable search results.") from error
