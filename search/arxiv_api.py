"""Search and normalize preprints from the arXiv Atom API."""

import re
import xml.etree.ElementTree as ET
from typing import Any

from core.config import get_secret
from search.common import SearchError, get_response, normalize_doi, normalize_year


_URL = "https://export.arxiv.org/api/query"
_ATOM = "{http://www.w3.org/2005/Atom}"
_ARXIV = "{http://arxiv.org/schemas/atom}"


def _text(element: ET.Element, path: str) -> str | None:
    found = element.find(path)
    return " ".join((found.text or "").split()) if found is not None else None


def _paper(entry: ET.Element) -> dict[str, Any] | None:
    entry_id = _text(entry, f"{_ATOM}id")
    if not entry_id:
        return None
    match = re.search(r"/abs/([^?#]+)", entry_id)
    arxiv_id = match.group(1) if match else entry_id.rsplit("/", 1)[-1]
    arxiv_id = re.sub(r"v\d+$", "", arxiv_id)
    published = _text(entry, f"{_ATOM}published")
    year = normalize_year(published[:4] if published else None)
    authors = [
        name
        for name in (
            _text(author, f"{_ATOM}name")
            for author in entry.findall(f"{_ATOM}author")
        )
        if name
    ]
    categories = [category.get("term", "") for category in entry.findall(f"{_ATOM}category")]
    journal_ref = _text(entry, f"{_ARXIV}journal_ref")
    return {
        "source": "arxiv",
        "external_id": arxiv_id,
        "doi": normalize_doi(_text(entry, f"{_ARXIV}doi")),
        "title": _text(entry, f"{_ATOM}title") or "",
        "authors": authors,
        "abstract": _text(entry, f"{_ATOM}summary"),
        "year": year,
        "venue": journal_ref or (", ".join(categories[:2]) or None),
        "citation_count": 0,
        "pdf_url": f"https://arxiv.org/pdf/{arxiv_id}",
        "landing_url": f"https://arxiv.org/abs/{arxiv_id}",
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
    """Search arXiv once and apply the requested year range locally."""
    del open_access_only
    contact_email = get_secret("CONTACT_EMAIL")
    if not contact_email:
        raise SearchError("arxiv", "Set CONTACT_EMAIL before searching arXiv.")
    response = get_response(
        "arxiv",
        _URL,
        params={
            "search_query": f"all:{query}",
            "start": 0,
            "max_results": max(1, min(int(limit), 200)),
        },
        headers={"User-Agent": f"ScholarScope/1.0 (mailto:{contact_email})"},
    )
    try:
        root = ET.fromstring(response.content)
        papers = [_paper(entry) for entry in root.findall(f"{_ATOM}entry")]
    except (ET.ParseError, TypeError, AttributeError, KeyError) as error:
        raise SearchError("arxiv", "arXiv returned unreadable search results.") from error
    return [
        paper
        for paper in papers
        if paper is not None
        and (year_from is None or (paper["year"] is not None and paper["year"] >= year_from))
        and (year_to is None or (paper["year"] is not None and paper["year"] <= year_to))
    ]
