"""Test PDF download, page extraction, and chunking without database calls."""

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from ingest.chunker import chunk_pages  # noqa: E402
from ingest.pdf_loader import download_pdf, extract_pages  # noqa: E402


_DEFAULT_PDF_URL = "https://arxiv.org/pdf/1706.03762"


def main() -> int:
    """Run the local parsing smoke test."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf_url", nargs="?", default=_DEFAULT_PDF_URL)
    args = parser.parse_args()

    pdf_bytes = download_pdf(args.pdf_url)
    if pdf_bytes is None:
        print("PDF download failed or the URL did not return a PDF.")
        return 1

    pages = extract_pages(pdf_bytes)
    chunks = chunk_pages(pages)
    print(f"Page count: {len(pages)}")
    print(f"Chunk count: {len(chunks)}")
    for index, chunk in enumerate(chunks[:2], start=1):
        print(
            f"\nChunk {index} (page {chunk['page_number']}):\n"
            f"{chunk['content']}"
        )
    if not chunks:
        print("No extractable text produced chunks.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
