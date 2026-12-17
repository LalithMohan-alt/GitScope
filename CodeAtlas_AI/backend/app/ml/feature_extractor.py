from __future__ import annotations

import math
import re
from collections import Counter
from pathlib import PurePosixPath


TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z_0-9]+")
COMMENT_RE = {
    ".py": re.compile(r"^\s*#|\"\"\".*?\"\"\"|'''.*?'''", re.MULTILINE | re.DOTALL),
    ".js": re.compile(r"^\s*//|/\*.*?\*/", re.MULTILINE | re.DOTALL),
    ".jsx": re.compile(r"^\s*//|/\*.*?\*/", re.MULTILINE | re.DOTALL),
    ".ts": re.compile(r"^\s*//|/\*.*?\*/", re.MULTILINE | re.DOTALL),
    ".tsx": re.compile(r"^\s*//|/\*.*?\*/", re.MULTILINE | re.DOTALL),
    ".java": re.compile(r"^\s*//|/\*.*?\*/", re.MULTILINE | re.DOTALL),
    ".go": re.compile(r"^\s*//|/\*.*?\*/", re.MULTILINE | re.DOTALL),
    ".html": re.compile(r"<!--.*?>", re.DOTALL),
    ".css": re.compile(r"/\*.*?\*/", re.DOTALL),
    ".sql": re.compile(r"^\s*--|/\*.*?\*/", re.MULTILINE | re.DOTALL),
}


def _comment_ratio(content: str, ext: str) -> float:
    if not content:
        return 0.0
    pattern = COMMENT_RE.get(ext)
    if not pattern:
        # generic fallback
        pattern = re.compile(r"(?m)^\s*(#|//|--)")
    commented = 0
    for m in pattern.finditer(content):
        chunk = m.group(0)
        commented += chunk.count("\n") + 1 if "\n" in chunk else 1
    lines = max(1, content.count("\n") + 1)
    return round(min(1.0, commented / lines), 4)


def extract_features(file_record: dict) -> dict:
    """Extract numeric/text features from an analyzed file record.

    Expected keys in file_record: path, extension/language, content, functions,
    classes, imports, size (optional).
    """
    content = file_record.get("content") or ""
    path = str(file_record.get("path") or "")
    ext = str(file_record.get("extension") or PurePosixPath(path).suffix.lower())
    language = str(file_record.get("language") or "Other")
    lines = content.splitlines() or [""]
    tokens = TOKEN_RE.findall(content)
    token_counts = Counter(t.lower() for t in tokens)

    functions = file_record.get("functions") or []
    classes = file_record.get("classes") or []
    imports = file_record.get("imports") or []

    n_lines = len(lines)
    n_chars = len(content)
    n_tokens = len(tokens)
    avg_line_len = (sum(len(l) for l in lines) / n_lines) if n_lines else 0.0
    blank_lines = sum(1 for l in lines if not l.strip())
    blank_ratio = blank_lines / n_lines if n_lines else 0.0

    # Simple keyword signals used by classifiers/anomaly checks.
    lower = content.lower()
    keyword_flags = {
        "has_test": int(bool(re.search(r"(?m)^\s*(def test_|class Test|describe\(|it\()", lower))),
        "has_route": int(bool(re.search(r"\b(route|router|app\.get|app\.post|fastapi|flask)\b", lower))),
        "has_db": int(bool(re.search(r"\b(select|insert|update|delete|sqlite|sqlalchemy|cursor|database)\b", lower))),
        "has_ui": int(bool(re.search(r"\b(window\.|document\.|react|component|html|css|dom)\b", lower))),
        "has_config": int(bool(re.search(r"\b(config|env|setting|yaml|toml|dotenv)\b", lower))),
    }

    return {
        "path": path,
        "name": PurePosixPath(path).name,
        "extension": ext,
        "language": language,
        "line_count": n_lines,
        "char_count": n_chars,
        "token_count": n_tokens,
        "avg_line_length": round(avg_line_len, 2),
        "blank_line_ratio": round(blank_ratio, 4),
        "comment_ratio": _comment_ratio(content, ext),
        "function_count": len(functions),
        "class_count": len(classes),
        "import_count": len(imports),
        "unique_token_count": len(token_counts),
        "top_tokens": [t for t, _ in token_counts.most_common(15)],
        **keyword_flags,
    }


def vectorize_features(features: dict) -> list[float]:
    """Convert extracted features into a numeric vector for simple ML models."""
    return [
        float(features.get("line_count", 0)),
        float(features.get("char_count", 0)),
        float(features.get("token_count", 0)),
        float(features.get("avg_line_length", 0.0)),
        float(features.get("blank_line_ratio", 0.0)),
        float(features.get("comment_ratio", 0.0)),
        float(features.get("function_count", 0)),
        float(features.get("class_count", 0)),
        float(features.get("import_count", 0)),
        float(features.get("unique_token_count", 0)),
        float(features.get("has_test", 0)),
        float(features.get("has_route", 0)),
        float(features.get("has_db", 0)),
        float(features.get("has_ui", 0)),
        float(features.get("has_config", 0)),
    ]


def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    na = math.sqrt(sum(a * a for a in vec_a))
    nb = math.sqrt(sum(b * b for b in vec_b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)
