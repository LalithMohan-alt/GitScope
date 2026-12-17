from __future__ import annotations

from statistics import mean, pstdev

from .feature_extractor import extract_features


def _safe_stdev(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    return float(pstdev(values))


def detect_anomalies(file_records: list[dict], z_threshold: float = 2.5) -> dict:
    """Detect simple structural anomalies across project files.

    Heuristics (local, explainable):
    - very large files compared to project distribution
    - very high function/class counts
    - very low comment ratio on large code files
    - unusually dense/long lines
    """
    if not file_records:
        return {"summary": {"files": 0, "anomalies": 0}, "files": []}

    feats = [extract_features(r) for r in file_records]
    metrics = ["line_count", "char_count", "function_count", "class_count", "import_count", "avg_line_length"]
    stats = {}
    for m in metrics:
        vals = [float(f.get(m, 0.0)) for f in feats]
        stats[m] = {"mean": mean(vals), "stdev": _safe_stdev(vals)}

    results = []
    anomaly_count = 0
    for record, f in zip(file_records, feats):
        reasons = []
        score = 0.0
        for m in metrics:
            val = float(f.get(m, 0.0))
            mu = stats[m]["mean"]
            sd = stats[m]["stdev"]
            if sd > 0:
                z = (val - mu) / sd
                if z >= z_threshold and val > mu:
                    reasons.append(f"{m} is high (z={z:.2f}, value={val:.0f}, mean={mu:.1f})")
                    score += min(3.0, z / z_threshold)

        # Domain-specific checks
        if f.get("line_count", 0) >= 500 and f.get("comment_ratio", 0.0) < 0.02 and f.get("extension") in {".py", ".js", ".ts", ".tsx", ".java", ".go"}:
            reasons.append("large code file with very low comment ratio")
            score += 1.2
        if f.get("function_count", 0) >= 25 and f.get("class_count", 0) == 0:
            reasons.append("many functions with no classes (possible god module)")
            score += 0.8
        if f.get("avg_line_length", 0) > 160:
            reasons.append("very long average line length")
            score += 0.6

        is_anomaly = score >= 1.0
        if is_anomaly:
            anomaly_count += 1
        results.append({
            "path": record.get("path"),
            "is_anomaly": is_anomaly,
            "anomaly_score": round(score, 3),
            "reasons": reasons,
            "metrics": {k: f.get(k) for k in metrics + ["comment_ratio"]},
        })

    # Sort anomalies first
    results.sort(key=lambda x: (not x["is_anomaly"], -x["anomaly_score"], x["path"] or ""))
    return {
        "summary": {
            "files": len(file_records),
            "anomalies": anomaly_count,
            "z_threshold": z_threshold,
        },
        "files": results,
    }


def detect_file_anomalies(file_record: dict, project_records: list[dict] | None = None) -> dict:
    """Convenience wrapper for a single file; uses project context when provided."""
    context = project_records or [file_record]
    result = detect_anomalies(context)
    for item in result["files"]:
        if item["path"] == file_record.get("path"):
            return item
    return {"path": file_record.get("path"), "is_anomaly": False, "anomaly_score": 0.0, "reasons": [], "metrics": {}}
