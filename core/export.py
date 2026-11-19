"""Export saved research operations as readable Markdown."""

import json
from typing import Any


def _markdown_value(value: Any) -> str:
    """Render strings and structured values without interpreting Markdown input."""
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, indent=2)


def to_markdown(item: dict[str, Any]) -> str:
    """Convert a saved workspace item into a portable Markdown document."""
    title = str(item.get("title") or "Research result")
    result = item.get("result") or {}
    if not isinstance(result, dict):
        result = {"result": result}
    lines = [f"# {title}", ""]
    summary = str(item.get("summary") or "").strip()
    if summary:
        lines.extend((summary, ""))

    item_type = str(item.get("type") or "")
    if item_type == "merge":
        if result.get("synthesis"):
            lines.extend(("## Synthesis", "", _markdown_value(result["synthesis"]), ""))
        for key, heading in (
            ("agreements", "Agreements"),
            ("open_questions", "Open questions — Hypothesis - needs human validation"),
        ):
            values = result.get(key) or []
            if not isinstance(values, list):
                values = [values]
            if values:
                lines.extend((f"## {heading}", ""))
                lines.extend(f"- {_markdown_value(value)}" for value in values)
                lines.append("")
    elif item_type == "compare":
        for key, heading in (
            ("similarities", "Similarities"),
            ("differences", "Differences"),
            ("contradictions", "Contradictions"),
        ):
            values = result.get(key) or []
            if not isinstance(values, list):
                values = [values]
            if values:
                lines.extend((f"## {heading}", ""))
                lines.extend(f"- {_markdown_value(value)}" for value in values)
                lines.append("")
        aspects = result.get("aspects") or []
        if aspects:
            lines.extend(("## Comparison by aspect", ""))
            for aspect in aspects:
                if not isinstance(aspect, dict):
                    continue
                lines.extend(
                    (
                        f"### {aspect.get('aspect', 'Aspect')}",
                        "",
                        _markdown_value(aspect.get("per_paper") or {}),
                        "",
                    )
                )
    if item_type in {"compare", "merge"}:
        evidence = result.get("evidence") or []
        if isinstance(evidence, list) and evidence:
            lines.extend(("## Evidence", ""))
            for source in evidence:
                if not isinstance(source, dict):
                    continue
                ref = str(source.get("ref") or "")
                paper = str(source.get("paper_title") or "Untitled paper")
                page = source.get("page")
                location = f"page {page}" if page not in (None, 0) else "abstract"
                lines.extend(
                    (
                        f"### [{ref}] {paper} — {location}",
                        "",
                        str(source.get("text") or ""),
                        "",
                    )
                )
    elif item_type == "hub":
        concepts = result.get("concepts") or {}
        if not isinstance(concepts, dict):
            concepts = {}
        for category, items in concepts.items():
            if not isinstance(items, list):
                continue
            lines.extend((f"## {str(category).title()}", ""))
            for concept in items or []:
                if not isinstance(concept, dict):
                    continue
                name = str(concept.get("name") or "Concept")
                evidence = str(concept.get("evidence") or "")
                page = concept.get("page")
                suffix = f" (page {page})" if page else ""
                lines.append(f"- **{name}**{suffix}: {evidence}")
            lines.append("")
    else:
        lines.extend(("## Result", "", _markdown_value(result), ""))
    return "\n".join(lines).rstrip() + "\n"
