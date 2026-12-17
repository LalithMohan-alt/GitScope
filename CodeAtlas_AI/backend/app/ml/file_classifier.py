from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from .feature_extractor import extract_features, vectorize_features


LABELS = [
    "frontend",
    "backend",
    "database",
    "config",
    "test",
    "docs",
    "script",
    "unknown",
]

MODEL_PATH = Path(__file__).resolve().parents[3] / "ml_models" / "file_classifier.json"
DATASET_PATH = Path(__file__).resolve().parents[3] / "ml_data" / "file_classification_dataset.csv"


def _heuristic_classify(path: str, content: str, features: dict[str, Any]) -> tuple[str, float, str]:
    """Deterministic fallback classifier.

    Priority is deliberate: path and extension signals outrank loose content
    keywords, so a Python backend module is not mislabeled as UI because its
    comments happen to mention HTML.
    """
    p = str(path or "").lower().replace("\\", "/")
    parts = [part for part in p.split("/") if part]
    name = str(features.get("name") or "").lower()
    stem = name.rsplit(".", 1)[0] if "." in name else name
    ext = (features.get("extension") or "").lower()

    # 1. Test/spec paths are the strongest signal.
    if (
        any(part in {"test", "tests", "__tests__", "spec", "specs"} for part in parts)
        or stem.startswith("test_")
        or stem.endswith("_test")
        or stem.endswith(".test")
        or stem.endswith(".spec")
    ):
        return "test", 0.9, "test/spec path or filename"

    # 2. Documentation and configuration are unambiguous by extension/name.
    if ext in {".md", ".rst", ".txt"} or stem in {"readme", "changelog", "license"}:
        return "docs", 0.86, "documentation extension or filename"
    if (
        name in {"dockerfile", ".env", ".env.example", "package.json", "requirements.txt"}
        or ext in {".yml", ".yaml", ".toml", ".ini", ".cfg"}
        or any(part in {"config", "settings", ".github"} for part in parts)
    ):
        return "config", 0.84, "configuration filename, extension or path"

    # 3. Scripts.
    if ext in {".sh", ".bat", ".ps1", ".cmd"} or any(part in {"scripts", "script"} for part in parts):
        return "script", 0.78, "script extension or path"

    # 4. Data/storage layers.
    if (
        ext == ".sql"
        or any(part in {"migration", "migrations", "schema", "repository", "repositories"} for part in parts)
        or (ext == ".py" and stem in {"models", "model", "database", "db"})
    ):
        return "database", 0.8, "database path, extension or filename"

    # 5. Frontend paths/extensions.
    if (
        ext in {".html", ".css", ".scss", ".jsx", ".tsx", ".vue"}
        or any(part in {"frontend", "client", "components", "views", "static", "public"} for part in parts)
    ):
        return "frontend", 0.84, "frontend extension or path"
    if ext in {".js", ".ts"} and any(part in {"components", "pages", "ui", "assets"} for part in parts):
        return "frontend", 0.8, "frontend path"

    # 6. Backend code paths/extensions.
    if (
        ext in {".py", ".js", ".ts", ".java", ".go", ".rs", ".php", ".rb"}
        or any(part in {"backend", "server", "api", "routes", "services", "controllers"} for part in parts)
    ):
        return "backend", 0.7, "source-code extension or backend path"

    # 7. Weak content signals only for ambiguous file types.
    if ext in {"", ".json", ".xml", ".unknown"}:
        if features.get("has_ui"):
            return "frontend", 0.55, "ambiguous file with UI keywords"
        if features.get("has_route"):
            return "backend", 0.55, "ambiguous file with route keywords"
        if features.get("has_db"):
            return "database", 0.55, "ambiguous file with database keywords"
        if features.get("has_config"):
            return "config", 0.55, "ambiguous file with config keywords"

    return "unknown", 0.4, "no strong heuristic match"


def load_model() -> dict | None:
    if not MODEL_PATH.exists():
        return None
    try:
        return json.loads(MODEL_PATH.read_text(encoding="utf-8"))
    except Exception:
        return None


def _model_feature_map(file_record: dict, features: dict[str, Any]) -> dict[str, float]:
    """Build the flat feature map used by the trained JSON model."""
    fmap = {k: float(v) for k, v in features.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}
    path = str(file_record.get("path") or "").lower()
    name = str(features.get("name") or "").lower()
    ext = str(features.get("extension") or "").lower()

    for token in (
        "test", "spec", "frontend", "client", "component", "backend", "server", "api",
        "route", "database", "models", "schema", "migration", "config", "settings",
        "scripts", "docs", "readme", "requirements", "docker",
    ):
        fmap[f"path_keyword_{token}"] = 1.0 if token in path else 0.0
    for ext_key in ("py", "js", "jsx", "ts", "tsx", "java", "go", "rs", "html", "css", "scss", "sql", "md", "yml", "yaml", "toml", "sh", "bat", "json"):
        fmap[f"ext_{ext_key}"] = 1.0 if ext == f".{ext_key}" else 0.0
    fmap["name_test_prefix"] = 1.0 if name.startswith("test_") or name.startswith("test.") else 0.0
    fmap["name_readme"] = 1.0 if "readme" in name else 0.0
    fmap["name_config"] = 1.0 if name in {".env", ".env.example", "dockerfile", "requirements.txt"} else 0.0
    return fmap


def _score_with_model(model: dict, fmap: dict[str, float]) -> tuple[str, float, str] | None:
    """Very small linear scoring model: {"bias":{label:..},"weights":{label:{feature:..}}}."""
    weights = model.get("weights") or {}
    biases = model.get("bias") or {}
    if not weights:
        return None
    scores: dict[str, float] = {}
    for label, wmap in weights.items():
        score = float(biases.get(label, 0.0))
        for k, w in (wmap or {}).items():
            score += float(w) * float(fmap.get(k, 0.0))
        scores[label] = score
    if not scores:
        return None
    best = max(scores, key=scores.get)
    exp_vals = {k: pow(2.718281828, min(20.0, max(-20.0, v))) for k, v in scores.items()}
    total = sum(exp_vals.values()) or 1.0
    conf = exp_vals[best] / total
    return best, round(float(conf), 4), "loaded linear model"


def classify_file(file_record: dict) -> dict:
    """Classify a file into a role/category.

    Returns: {label, confidence, reason, features}
    """
    features = extract_features(file_record)
    fmap = _model_feature_map(file_record, features)
    model = load_model()
    model_result = _score_with_model(model, fmap) if model else None
    # Only trust the trained model when it is meaningfully confident; otherwise
    # fall back to the deterministic heuristic (safe default for a fresh venv).
    if model_result and model_result[1] >= 0.45:
        label, confidence, reason = model_result
    else:
        label, confidence, reason = _heuristic_classify(file_record.get("path", ""), file_record.get("content", ""), features)
    return {
        "path": file_record.get("path"),
        "label": label,
        "confidence": confidence,
        "reason": reason,
        "features": {k: features[k] for k in ("line_count", "function_count", "class_count", "import_count", "comment_ratio") if k in features},
    }


def classify_files(file_records: list[dict]) -> list[dict]:
    return [classify_file(r) for r in file_records]


def train_from_csv(dataset_path: Path = DATASET_PATH, output_path: Path = MODEL_PATH) -> dict:
    """Train a tiny Naive-Bayes-like centroid/weight model from CSV.

    CSV columns expected: path,label and optionally content-derived numeric fields.
    This is intentionally simple and dependency-free; it produces a JSON artifact.
    """
    if not dataset_path.exists():
        raise FileNotFoundError(f"Dataset not found: {dataset_path}")

    rows: list[dict[str, str]] = []
    with dataset_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if row.get("label"):
                rows.append(row)
    if not rows:
        raise ValueError("Dataset is empty or missing 'label' column.")

    # Use numeric columns if present; otherwise learn path-keyword priors only.
    numeric_cols = []
    for col in rows[0].keys():
        if col in {"path", "label", "content"}:
            continue
        try:
            float(rows[0].get(col) or 0)
            numeric_cols.append(col)
        except Exception:
            pass

    per_label: dict[str, list[dict[str, float]]] = {lbl: [] for lbl in LABELS}
    priors: dict[str, int] = {lbl: 0 for lbl in LABELS}
    for row in rows:
        label = row["label"].strip().lower()
        if label not in per_label:
            per_label[label] = []
            priors[label] = 0
        priors[label] += 1
        fake_features = {
            "name": row.get("path", "").split("/")[-1],
            "extension": "." + row.get("path", "").rsplit(".", 1)[-1].lower() if "." in row.get("path", "") else "",
            **{c: float(row.get(c) or 0.0) for c in numeric_cols},
        }
        per_label[label].append(_model_feature_map({"path": row.get("path", "")}, fake_features))

    all_feature_keys = set()
    for vecs in per_label.values():
        for vec in vecs:
            all_feature_keys.update(vec.keys())

    weights: dict[str, dict[str, float]] = {}
    bias: dict[str, float] = {}
    total = sum(priors.values()) or 1
    for label, vecs in per_label.items():
        if not vecs:
            continue
        weights[label] = {}
        for c in sorted(all_feature_keys):
            avg = sum(v.get(c, 0.0) for v in vecs) / len(vecs)
            weights[label][c] = round(avg, 6)
        bias[label] = round((priors.get(label, 0) / total) - (1.0 / max(2, len(per_label))), 6)

    model = {
        "type": "simple-linear-centroid",
        "labels": sorted(weights.keys()),
        "feature_keys": sorted(all_feature_keys),
        "numeric_columns": numeric_cols,
        "weights": weights,
        "bias": bias,
        "trained_rows": len(rows),
        "dataset": str(dataset_path.name),
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(model, indent=2), encoding="utf-8")
    return model
