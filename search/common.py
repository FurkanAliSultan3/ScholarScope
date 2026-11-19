"""Shared search errors, HTTP handling, and paper-field normalization."""

import re
import time
from typing import Any
from urllib.parse import urlparse

import requests


class SearchError(Exception):
    """A provider-specific failure safe to display as a search warning."""

    def __init__(self, source: str, message: str) -> None:
        super().__init__(message)
        self.source = source
        self.message = message


def get_response(
    source: str,
    url: str,
    *,
    params: dict[str, Any],
    headers: dict[str, str] | None = None,
) -> requests.Response:
    """GET a search endpoint with a timeout and one retry for rate limits."""
    for attempt in range(2):
        try:
            response = requests.get(url, params=params, headers=headers, timeout=15)
        except requests.RequestException as error:
            raise SearchError(source, f"{source} is temporarily unavailable.") from error

        if response.status_code == 429 and attempt == 0:
            time.sleep(1)
            continue
        if response.status_code == 429:
            message = (
                "Semantic Scholar is rate limiting the shared unauthenticated pool. "
                "Try again later or configure an API key."
                if source == "semantic_scholar"
                else f"{source} is rate limiting requests. Please try again shortly."
            )
            raise SearchError(source, message)
        try:
            response.raise_for_status()
            return response
        except requests.RequestException as error:
            raise SearchError(
                source, f"{source} returned an unsuccessful response."
            ) from error

    raise SearchError(source, f"{source} is rate limiting requests.")


def normalize_doi(value: Any) -> str | None:
    """Normalize DOI strings into lowercase values without resolver URLs."""
    if not value:
        return None
    doi = str(value).strip().lower()
    doi = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", doi)
    return doi or None


def normalize_year(value: Any) -> int | None:
    """Convert provider year values to integers when possible."""
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def is_http_url(value: Any) -> bool:
    """Return whether a value is a safe HTTP or HTTPS link."""
    if not value:
        return False
    return urlparse(str(value)).scheme.lower() in {"http", "https"}
