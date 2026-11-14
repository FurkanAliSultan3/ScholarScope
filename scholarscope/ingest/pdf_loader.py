"""Download size-limited PDF files and extract page-numbered text."""

import os
from pathlib import Path
import sys
from typing import Any

# Keep the handle alive so Windows can load the VC runtime bundled in the venv.
_DLL_DIRECTORY_HANDLE = (
    os.add_dll_directory(str(Path(sys.executable).parent))
    if os.name == "nt"
    else None
)

import fitz
import requests

from core.config import get_secret


_MAX_PDF_BYTES = 25 * 1024 * 1024
_DOWNLOAD_CHUNK_BYTES = 64 * 1024


def download_pdf(url: str | None) -> bytes | None:
    """Download a real PDF within the size limit, returning None on any failure."""
    if not url:
        return None
    contact_email = get_secret("CONTACT_EMAIL", "CONTACT_EMAIL not configured")
    headers = {"User-Agent": f"ScholarScope/1.0 (mailto:{contact_email})"}
    try:
        with requests.get(
            url,
            headers=headers,
            timeout=30,
            stream=True,
        ) as response:
            response.raise_for_status()
            content_length = response.headers.get("Content-Length")
            if content_length and int(content_length) > _MAX_PDF_BYTES:
                return None

            data = bytearray()
            for block in response.iter_content(chunk_size=_DOWNLOAD_CHUNK_BYTES):
                if not block:
                    continue
                data.extend(block)
                if len(data) > _MAX_PDF_BYTES:
                    return None
            result = bytes(data)
            return result if result.startswith(b"%PDF") else None
    except Exception:
        return None


def extract_pages(pdf_bytes: bytes) -> list[tuple[int, str]]:
    """Extract text from pages with at least 50 characters; do not perform OCR."""
    if not pdf_bytes:
        return []
    document: Any | None = None
    try:
        document = fitz.open(stream=pdf_bytes, filetype="pdf")
        pages: list[tuple[int, str]] = []
        for index, page in enumerate(document):
            text = page.get_text("text").strip()
            if len(text) >= 50:
                pages.append((index + 1, text))
        return pages
    except Exception:
        return []
    finally:
        if document is not None:
            document.close()
