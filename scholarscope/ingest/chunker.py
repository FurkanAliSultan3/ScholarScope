"""Clean and split page text into overlapping, bounded RAG chunks."""

import re

from core.config import MAX_CHUNKS_PER_PAPER


_SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?])\s+")
_REFERENCES_HEADING = re.compile(r"^(?:references|bibliography)$", re.IGNORECASE)


def clean_text(text: str) -> str:
    """Join line-wrapped hyphenated words and collapse whitespace."""
    joined = re.sub(r"(?<=\w)-[ \t]*\r?\n[ \t]*(?=\w)", "", text)
    return re.sub(r"\s+", " ", joined).strip()


def _content_pages(pages: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """Drop reference pages when a heading begins in the final 40%."""
    if not pages:
        return []
    total_pages = max(page_number for page_number, _ in pages)
    threshold = total_pages * 0.6
    for index, (page_number, raw_text) in enumerate(pages):
        first_line = next(
            (line.strip() for line in raw_text.splitlines() if line.strip()), ""
        )
        if page_number > threshold and _REFERENCES_HEADING.fullmatch(first_line):
            return pages[:index]
    return pages


def _next_end(text: str, start: int, target: int) -> int:
    """Choose a sentence boundary before the target, falling back to whitespace."""
    boundaries = [
        start + match.start()
        for match in _SENTENCE_BOUNDARY.finditer(text[start:target])
    ]
    if boundaries:
        return boundaries[-1]
    boundary = text.rfind(" ", start, target)
    return boundary if boundary > start else target


def _page_chunks(
    page_number: int,
    text: str,
    chunk_size: int,
    overlap: int,
    first_index: int,
) -> list[dict[str, int | str]]:
    chunks: list[dict[str, int | str]] = []
    start = 0
    while start < len(text):
        target = min(start + chunk_size, len(text))
        end = target if target == len(text) else _next_end(text, start, target)
        if end <= start:
            end = target
        content = text[start:end].strip()
        if len(content) >= 100:
            chunks.append(
                {
                    "chunk_index": first_index + len(chunks),
                    "page_number": page_number,
                    "content": content,
                }
            )
        if end >= len(text):
            break
        next_start = max(start + 1, end - overlap)
        while next_start < end and not text[next_start - 1].isspace():
            next_start += 1
        start = next_start
    return chunks


def chunk_pages(
    pages: list[tuple[int, str]],
    chunk_size: int = 1000,
    overlap: int = 150,
) -> list[dict[str, int | str]]:
    """Chunk page text without crossing page boundaries or retaining references."""
    if chunk_size < 1:
        return []
    overlap = max(0, min(overlap, chunk_size - 1))
    chunks: list[dict[str, int | str]] = []
    for page_number, raw_text in _content_pages(pages):
        text = clean_text(raw_text)
        if text:
            chunks.extend(
                _page_chunks(page_number, text, chunk_size, overlap, len(chunks))
            )

    max_chunks = max(0, MAX_CHUNKS_PER_PAPER)
    if len(chunks) > max_chunks:
        if max_chunks == 0:
            return []
        if max_chunks == 1:
            chunks = [chunks[0]]
        else:
            selected = [
                round(index * (len(chunks) - 1) / (max_chunks - 1))
                for index in range(max_chunks)
            ]
            chunks = [chunks[index] for index in selected]

    for index, chunk in enumerate(chunks):
        chunk["chunk_index"] = index
    return chunks
