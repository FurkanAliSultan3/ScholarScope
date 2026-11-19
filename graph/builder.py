"""Build paper concept graphs using pure, deterministic functions."""

import re
from typing import Any


CATEGORY_LABELS = {
    "methods": "Methods",
    "datasets": "Datasets",
    "findings": "Findings",
    "limitations": "Limitations",
    "topics": "Topics",
}
_STOP_WORDS = {"the", "of", "and", "using", "based"}


def normalize_name(name: str) -> str:
    """Lowercase a concept name and remove punctuation and common filler words."""
    words = re.findall(r"[a-z0-9]+", str(name or "").lower())
    return " ".join(word for word in words if word not in _STOP_WORDS)


def _token_similarity(left: str, right: str) -> float:
    """Return token Jaccard similarity for two concept names."""
    left_tokens = set(normalize_name(left).split())
    right_tokens = set(normalize_name(right).split())
    if not left_tokens or not right_tokens:
        return 0.0
    return len(left_tokens & right_tokens) / len(left_tokens | right_tokens)


def _paper_node(paper: dict[str, Any], index: int = 0) -> dict[str, Any]:
    """Build a paper node with metadata needed by the graph detail panel."""
    paper_id = str(paper.get("paper_id") or paper.get("id") or f"paper-{index}")
    title = str(paper.get("title") or "Untitled paper")
    return {
        "id": f"paper:{paper_id}",
        "label": title,
        "type": "paper",
        "category": "paper",
        "evidence": "",
        "page": None,
        "size": 20,
        "paper_id": paper_id,
        "papers": [title],
    }


def build_hub_graph(
    paper: dict[str, Any], concepts: dict[str, Any]
) -> dict[str, list[dict[str, Any]]]:
    """Build a hub graph with a center paper, category nodes, and concepts."""
    center = _paper_node(paper)
    center["fx"] = 0
    center["fy"] = 0
    nodes = [center]
    links: list[dict[str, Any]] = []
    for category, label in CATEGORY_LABELS.items():
        category_id = f"category:{category}"
        nodes.append(
            {
                "id": category_id,
                "label": label,
                "type": "category",
                "category": category,
                "evidence": "",
                "page": None,
                "size": 13,
                "papers": [center["label"]],
            }
        )
        links.append(
            {"source": center["id"], "target": category_id, "type": "category"}
        )
        items = concepts.get(category) or []
        if not isinstance(items, list):
            continue
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()
            if not name:
                continue
            node_id = f"concept:{category}:{index}:{normalize_name(name)}"
            nodes.append(
                {
                    "id": node_id,
                    "label": name,
                    "type": "concept",
                    "category": category,
                    "evidence": str(item.get("evidence") or ""),
                    "page": item.get("page"),
                    "size": 7,
                    "papers": [center["label"]],
                }
            )
            links.append(
                {"source": category_id, "target": node_id, "type": "concept"}
            )
    return {"nodes": nodes, "links": links}


def build_compare_graph(
    papers: list[dict[str, Any]],
    concepts_by_paper: dict[str, dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    """Build a cross-paper graph, merging sufficiently similar concepts."""
    nodes: list[dict[str, Any]] = []
    links: list[dict[str, Any]] = []
    concepts: list[dict[str, Any]] = []
    paper_nodes: dict[str, dict[str, Any]] = {}

    for paper_index, paper in enumerate(papers):
        paper_node = _paper_node(paper, paper_index)
        paper_id = paper_node["paper_id"]
        paper_nodes[paper_id] = paper_node
        nodes.append(paper_node)
        paper_concepts = concepts_by_paper.get(paper_id) or {}
        for category in CATEGORY_LABELS:
            items = paper_concepts.get(category) or []
            if not isinstance(items, list):
                continue
            for item in items:
                if not isinstance(item, dict):
                    continue
                name = str(item.get("name") or "").strip()
                if not name:
                    continue
                normalized = normalize_name(name)
                matched = next(
                    (
                        concept
                        for concept in concepts
                        if normalized
                        and (
                            normalized == concept["normalized"]
                            or _token_similarity(name, concept["label"]) >= 0.6
                        )
                    ),
                    None,
                )
                if matched is None:
                    matched = {
                        "id": f"concept:{len(concepts)}",
                        "label": name,
                        "type": "concept",
                        "category": category,
                        "evidence": str(item.get("evidence") or ""),
                        "page": item.get("page"),
                        "size": 8,
                        "shared_count": 0,
                        "papers": [],
                        "paper_ids": [],
                        "normalized": normalized,
                    }
                    concepts.append(matched)
                    nodes.append(matched)
                if paper_id not in matched["paper_ids"]:
                    matched["papers"].append(paper_node["label"])
                    matched["paper_ids"].append(paper_id)
                    matched["shared_count"] += 1
                    links.append(
                        {
                            "source": paper_node["id"],
                            "target": matched["id"],
                            "type": "concept",
                        }
                    )

    for node in concepts:
        if node["shared_count"] >= 2:
            node["type"] = "shared"
            node["size"] = 13
        node.pop("normalized", None)
        node.pop("paper_ids", None)

    by_openalex_id = {
        str((paper.get("raw") or {}).get("openalex_id") or "").rstrip("/"): paper_nodes[
            _paper_node(paper, index)["paper_id"]
        ]
        for index, paper in enumerate(papers)
        if isinstance(paper.get("raw"), dict)
        and (paper.get("raw") or {}).get("openalex_id")
    }
    for paper in papers:
        source_id = str(paper.get("paper_id") or paper.get("id") or "")
        source = paper_nodes.get(source_id)
        if source is None:
            continue
        references = paper.get("referenced_works") or []
        if not isinstance(references, list):
            continue
        for reference in references:
            target = by_openalex_id.get(str(reference).rstrip("/"))
            if target and source["id"] != target["id"]:
                links.append(
                    {
                        "source": source["id"],
                        "target": target["id"],
                        "type": "cites",
                    }
                )
    return {"nodes": nodes, "links": links}
