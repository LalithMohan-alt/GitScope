from __future__ import annotations

import re
from collections import Counter

from .feature_extractor import extract_features, vectorize_features, cosine_similarity


TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z_0-9]+")


def _token_set(text: str) -> set[str]:
    return {t.lower() for t in TOKEN_RE.findall(text or "") if len(t) > 1}


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def build_index(file_records: list[dict]) -> list[dict]:
    index = []
    for r in file_records:
        content = r.get("content") or ""
        feats = extract_features(r)
        index.append({
            "path": r.get("path"),
            "language": r.get("language"),
            "tokens": _token_set(content),
            "vector": vectorize_features(feats),
            "features": feats,
        })
    return index


def similar_files(file_records: list[dict], target_path: str, top_k: int = 5) -> dict:
    """Find files similar to the target file using token Jaccard + feature cosine."""
    index = build_index(file_records)
    target = next((x for x in index if x["path"] == target_path), None)
    if not target:
        return {"target": target_path, "results": [], "error": "Target file not found."}

    scored = []
    for item in index:
        if item["path"] == target_path:
            continue
        jacc = _jaccard(target["tokens"], item["tokens"])
        cos = cosine_similarity(target["vector"], item["vector"])
        # weighted blend: content overlap + structural similarity
        score = (0.65 * jacc) + (0.35 * max(0.0, cos))
        scored.append({
            "path": item["path"],
            "language": item["language"],
            "similarity": round(float(score), 4),
            "token_jaccard": round(float(jacc), 4),
            "feature_cosine": round(float(cos), 4),
            "shared_signals": {
                "line_count": item["features"].get("line_count"),
                "function_count": item["features"].get("function_count"),
                "class_count": item["features"].get("class_count"),
            },
        })

    scored.sort(key=lambda x: (-x["similarity"], x["path"] or ""))
    return {"target": target_path, "results": scored[: max(1, top_k)]}


def similarity_matrix(file_records: list[dict], top_k: int = 3) -> list[dict]:
    """Return per-file top similar neighbors (compact matrix view)."""
    index = build_index(file_records)
    out = []
    for item in index:
        row = similar_files(file_records, item["path"], top_k=top_k)
        out.append({"path": item["path"], "neighbors": row.get("results", [])})
    return out
