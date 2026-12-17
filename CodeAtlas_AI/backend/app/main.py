from collections import Counter
from datetime import datetime, timezone
from pathlib import PurePosixPath
from statistics import mean, median
from uuid import uuid4
import hashlib
import json
import re
import urllib.error
import urllib.request

from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from .analyzer import read_archive, analyze_entries, classify_architecture
from .database import init_db, save_project, list_projects, get_project
from .ml.anomaly_detector import detect_anomalies, detect_file_anomalies
from .ml.feature_extractor import extract_features
from .ml.file_classifier import classify_file, classify_files
from .ml.similarity_engine import similar_files

app = FastAPI(title="GitScope", version="1.0.0",
              description="A local-first codebase explorer and AI-ready analysis platform.")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
init_db()

@app.get("/health")
def health():
    return {"status": "ok", "service": "GitScope"}

@app.get("/api/projects")
def projects():
    return list_projects()

@app.post("/api/projects/upload")
async def upload_project(file: UploadFile = File(...)):
    if not file.filename or not file.filename.lower().endswith(".zip"):
        raise HTTPException(400, "Please upload a .zip archive.")
    raw = await file.read()
    try:
        entries = read_archive(raw)
        analysis = analyze_entries(entries)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    project_id = str(uuid4())[:8]
    name = PurePosixPath(file.filename).stem[:80] or "Untitled project"
    created = datetime.now(timezone.utc).isoformat()
    analysis["architecture"] = classify_architecture(analysis["files"])
    # Keep content in the DB for this local MVP; do not expose it in summary endpoints.
    save_project(project_id, name, created, analysis)
    return {"id": project_id, "name": name, "created_at": created,
            "file_count": analysis["file_count"], "languages": analysis["languages"]}

def require_project(project_id):
    p = get_project(project_id)
    if not p:
        raise HTTPException(404, "Project not found.")
    return p


def _find_file(files, file_id):
    return next((x for x in files if x["id"] == str(file_id)), None)


def _complexity_score(features):
    raw = (
        features.get("function_count", 0) * 3.0
        + features.get("class_count", 0) * 2.0
        + features.get("line_count", 0) / 10.0
        + features.get("import_count", 0) * 1.5
    )
    return round(min(100.0, raw), 1)


def _content_fingerprint(content):
    normalized = re.sub(r"\s+", " ", content or "").strip()
    return hashlib.sha1(normalized.encode("utf-8", errors="replace")).hexdigest()


def _quality_check(name, status, detail, score):
    return {"name": name, "status": status, "detail": detail, "score": score}


def build_insights(analysis):
    """Build explainable, deterministic intelligence from stored static analysis."""
    files = analysis.get("files", [])
    edges = analysis.get("edges", [])
    if not files:
        empty = {"summary": {"files": 0}, "classifications": [], "classification_distribution": {},
                 "anomalies": {"summary": {"files": 0, "anomalies": 0}, "files": []},
                 "hotspots": [], "similarities": [], "quality_checks": [], "health_score": 0}
        return empty

    feats = [extract_features(f) for f in files]
    classifications = classify_files(files)
    label_by_path = {c["path"]: c["label"] for c in classifications}
    class_dist = Counter(c["label"] for c in classifications)

    total_lines = sum(f.get("line_count", 0) for f in feats)
    total_chars = sum(f.get("char_count", 0) for f in feats)
    total_tokens = sum(f.get("token_count", 0) for f in feats)
    unique_tokens = sum(f.get("unique_token_count", 0) for f in feats)
    comment_lines = sum(f.get("comment_ratio", 0.0) * f.get("line_count", 0) for f in feats)
    blank_lines = sum(f.get("blank_line_ratio", 0.0) * f.get("line_count", 0) for f in feats)
    avg_comment = comment_lines / total_lines if total_lines else 0.0
    avg_blank = blank_lines / total_lines if total_lines else 0.0

    fingerprints = Counter(_content_fingerprint(f.get("content", "")) for f in files)
    duplicate_groups = sum(1 for c in fingerprints.values() if c > 1)
    duplicate_files = sum(c for c in fingerprints.values() if c > 1)
    linked_ids = set()
    for edge in edges:
        linked_ids.add(str(edge.get("source")))
        linked_ids.add(str(edge.get("target")))
    orphan_files = [f for f in files if f["id"] not in linked_ids]
    parse_errors = sum(1 for f in files if f.get("parse_error"))

    anomalies = detect_anomalies(files, z_threshold=2.2)
    flagged = [x for x in anomalies["files"] if x["is_anomaly"]]

    hotspots = []
    for f, ft in zip(files, feats):
        hotspots.append({
            "path": f["path"],
            "role": label_by_path.get(f["path"], "unknown"),
            "score": _complexity_score(ft),
            "lines": ft.get("line_count", 0),
            "functions": ft.get("function_count", 0),
            "classes": ft.get("class_count", 0),
            "imports": ft.get("import_count", 0),
            "comment_ratio": ft.get("comment_ratio", 0.0),
        })
    hotspots.sort(key=lambda x: (-x["score"], x["path"]))
    avg_complexity = round(mean(h["score"] for h in hotspots), 1)

    # Similarity is quadratic, so bound it to the most substantial files.
    candidates = sorted(files, key=lambda f: len(f.get("content") or ""), reverse=True)[:100]
    similarities = []
    for f in candidates:
        hit = similar_files(candidates, f["path"], top_k=3)
        if hit.get("results"):
            similarities.append({"path": f["path"], "neighbors": hit["results"]})
    similarities.sort(
        key=lambda row: max((n.get("similarity", 0.0) for n in row["neighbors"]), default=0.0),
        reverse=True,
    )

    penalty = 0.0
    penalty += min(22.0, len(flagged) / len(files) * 45.0)
    penalty += min(12.0, duplicate_files / len(files) * 25.0)
    penalty += min(10.0, len(orphan_files) / len(files) * 12.0)
    penalty += max(0.0, (0.08 - avg_comment) * 120.0)
    penalty += max(0.0, avg_complexity - 45.0) / 4.0
    health = round(max(12.0, 100.0 - penalty), 1)

    checks = [
        _quality_check("Parse coverage", "good" if parse_errors == 0 else "watch",
                       f"{len(files) - parse_errors} of {len(files)} files parsed cleanly.",
                       round((len(files) - parse_errors) / len(files) * 100, 1)),
        _quality_check("Comment signal", "good" if avg_comment >= 0.08 else "watch",
                       f"{avg_comment * 100:.1f}% of lines carry comments/docs.",
                       round(min(100.0, avg_comment * 800), 1)),
        _quality_check("Duplication", "good" if duplicate_groups == 0 else "watch",
                       f"{duplicate_groups} duplicate group(s) across {duplicate_files} file(s).",
                       100.0 if duplicate_groups == 0 else max(20.0, 100.0 - duplicate_files / len(files) * 180.0)),
        _quality_check("Connectivity", "good" if not orphan_files else "watch",
                       f"{len(orphan_files)} file(s) have no local import relationship.",
                       round((1 - len(orphan_files) / len(files)) * 100, 1)),
        _quality_check("Complexity", "good" if avg_complexity < 45 else "watch",
                       f"Average structural complexity index: {avg_complexity}.",
                       round(max(0.0, 100.0 - avg_complexity), 1)),
        _quality_check("Anomalies", "good" if not flagged else "attention",
                       f"{len(flagged)} outlier file(s) flagged by structural detection.",
                       100.0 if not flagged else max(10.0, 100.0 - len(flagged) / len(files) * 160.0)),
    ]

    return {
        "summary": {
            "total_lines": total_lines,
            "total_chars": total_chars,
            "total_tokens": total_tokens,
            "unique_tokens": unique_tokens,
            "avg_lines_per_file": round(total_lines / len(files), 1),
            "median_lines_per_file": median(f.get("line_count", 0) for f in feats),
            "avg_line_length": round(total_chars / total_lines, 1) if total_lines else 0.0,
            "comment_ratio": round(avg_comment, 4),
            "blank_ratio": round(avg_blank, 4),
            "code_ratio": round(max(0.0, 1.0 - avg_comment - avg_blank), 4),
            "avg_complexity": avg_complexity,
            "duplicate_groups": duplicate_groups,
            "duplicate_files": duplicate_files,
            "orphan_files": len(orphan_files),
            "flagged_files": len(flagged),
            "parse_errors": parse_errors,
            "edges_per_file": round(len(edges) / len(files), 2),
        },
        "classifications": classifications,
        "classification_distribution": dict(class_dist),
        "anomalies": anomalies,
        "hotspots": hotspots[:12],
        "similarities": similarities[:12],
        "quality_checks": checks,
        "health_score": health,
    }


@app.get("/api/projects/{project_id}")
def project_detail(project_id: str):
    p = require_project(project_id)
    a = p["analysis"]
    return {"id": p["id"], "name": p["name"], "created_at": p["created_at"],
            "file_count": a["file_count"], "function_count": a["function_count"],
            "class_count": a["class_count"], "languages": a["languages"],
            "architecture": a["architecture"], "edge_count": len(a["edges"])}

@app.get("/api/projects/{project_id}/files")
def project_files(project_id: str):
    p = require_project(project_id)
    return [{"id": f["id"], "path": f["path"], "language": f["language"],
             "size": f["size"], "functions": len(f["functions"]), "classes": len(f["classes"])}
            for f in p["analysis"]["files"]]

@app.get("/api/projects/{project_id}/files/{file_id}")
def project_file(project_id: str, file_id: str):
    p = require_project(project_id)
    f = next((x for x in p["analysis"]["files"] if x["id"] == file_id), None)
    if not f:
        raise HTTPException(404, "File not found.")
    return {k: f[k] for k in ("id","path","language","content","functions","classes","imports")}


@app.get("/api/projects/{project_id}/insights")
def project_insights(project_id: str):
    p = require_project(project_id)
    return build_insights(p["analysis"])


@app.get("/api/projects/{project_id}/files/{file_id}/insights")
def project_file_insights(project_id: str, file_id: str):
    p = require_project(project_id)
    files = p["analysis"]["files"]
    f = _find_file(files, file_id)
    if not f:
        raise HTTPException(404, "File not found.")

    features = extract_features(f)
    classification = classify_file(f)
    anomaly = detect_file_anomalies(f, files)
    pool = ([f] + [x for x in files if x["id"] != f["id"]])[:160]
    similarity = similar_files(pool, f["path"], top_k=5)

    edges = p["analysis"]["edges"]
    name_by_id = {x["id"]: PurePosixPath(x["path"]).name for x in files}
    incoming = [{"source": e["source"], "source_name": name_by_id.get(e["source"], e["source"])}
                for e in edges if str(e["target"]) == f["id"]]
    outgoing = [{"target": e["target"], "target_name": name_by_id.get(e["target"], e["target"])}
                for e in edges if str(e["source"]) == f["id"]]

    return {
        "file": {"id": f["id"], "path": f["path"], "language": f["language"]},
        "classification": classification,
        "features": features,
        "complexity_score": _complexity_score(features),
        "anomaly": anomaly,
        "similar_files": similarity.get("results", []),
        "relations": {"incoming": incoming, "outgoing": outgoing},
        "structure": {
            "functions": f.get("functions", []),
            "classes": f.get("classes", []),
            "imports": f.get("imports", []),
            "parse_error": f.get("parse_error", False),
        },
    }


@app.get("/api/projects/{project_id}/symbols")
def project_symbols(project_id: str):
    """Return a compact symbol/file index for fast overview detail panels."""
    p = require_project(project_id)
    files = p["analysis"]["files"]
    symbols = []
    file_rows = []
    for f in files:
        file_rows.append({
            "id": f["id"], "path": f["path"], "language": f["language"],
            "size": f.get("size", 0), "lines": len((f.get("content") or "").splitlines()),
            "functions": len(f.get("functions", [])), "classes": len(f.get("classes", [])),
            "imports": len(f.get("imports", [])),
        })
        for kind, items in (("function", f.get("functions", [])), ("class", f.get("classes", []))):
            for item in items:
                symbols.append({
                    "kind": kind, "name": item.get("name", ""), "line": item.get("line"),
                    "file_id": f["id"], "path": f["path"], "language": f["language"],
                })
    symbols.sort(key=lambda x: (x["path"], x["line"] or 0, x["name"]))
    return {"symbols": symbols, "files": file_rows}


@app.get("/api/projects/{project_id}/graph")
def project_graph(project_id: str):
    p = require_project(project_id)
    return {"nodes": p["analysis"]["nodes"], "edges": p["analysis"]["edges"]}

LLM_DEFAULT_BASE = "http://127.0.0.1:11434/v1"
LLM_DEFAULT_MODEL = "llama3.2"
LLM_TIMEOUT = 40


def llm_config(payload):
    cfg = payload.get("llm") if isinstance(payload, dict) else None
    if not isinstance(cfg, dict):
        cfg = {}
    base = str(cfg.get("baseUrl") or LLM_DEFAULT_BASE).strip().rstrip("/")
    if not re.match(r"^https?://", base, re.I):
        base = LLM_DEFAULT_BASE
    return {
        "enabled": bool(cfg.get("enabled")),
        "baseUrl": base,
        "model": (str(cfg.get("model") or "").strip()[:120] or LLM_DEFAULT_MODEL),
        "apiKey": str(cfg.get("apiKey") or "").strip()[:300],
    }


def llm_endpoint(cfg, suffix):
    return f"{cfg['baseUrl']}/{suffix}"


def llm_headers(cfg):
    headers = {"Content-Type": "application/json"}
    if cfg["apiKey"]:
        headers["Authorization"] = f"Bearer {cfg['apiKey']}"
    return headers


def llm_chat(cfg, messages, max_tokens=500):
    body = json.dumps({
        "model": cfg["model"],
        "messages": messages,
        "temperature": 0.2,
        "max_tokens": max_tokens,
    }).encode("utf-8")
    request = urllib.request.Request(
        llm_endpoint(cfg, "chat/completions"),
        data=body,
        headers=llm_headers(cfg),
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=LLM_TIMEOUT) as response:
        payload = json.loads(response.read().decode("utf-8"))
    return payload["choices"][0]["message"]["content"].strip()


def llm_models(cfg):
    request = urllib.request.Request(
        llm_endpoint(cfg, "models"), headers=llm_headers(cfg), method="GET"
    )
    with urllib.request.urlopen(request, timeout=LLM_TIMEOUT) as response:
        payload = json.loads(response.read().decode("utf-8"))
    return [str(item.get("id")) for item in payload.get("data", []) if item.get("id")]


def llm_error(exc):
    if isinstance(exc, urllib.error.HTTPError):
        try:
            detail = exc.read().decode("utf-8", "ignore")[:180]
        except Exception:
            detail = ""
        return f"HTTP {exc.code}: {detail or exc.reason}"
    if isinstance(exc, urllib.error.URLError):
        return f"unreachable ({exc.reason})"
    return str(exc)[:180]


@app.post("/api/llm/check")
def llm_check(payload: dict):
    cfg = llm_config(payload)
    try:
        models = llm_models(cfg)
    except Exception:
        models = []
    try:
        reply = llm_chat(
            cfg,
            [{"role": "user", "content": "Reply with only the word: ready"}],
            max_tokens=12,
        )
        return {
            "ok": True, "connected": True, "models": models, "model": cfg["model"],
            "endpoint": llm_endpoint(cfg, "chat/completions"),
            "message": f"Connected. Model replied: “{reply[:80]}”",
        }
    except Exception as exc:
        return {
            "ok": False, "connected": False, "models": models, "model": cfg["model"],
            "endpoint": llm_endpoint(cfg, "chat/completions"),
            "message": f"Could not connect — {llm_error(exc)}.",
        }


@app.post("/api/projects/{project_id}/explain")
def explain(project_id: str, payload: dict):
    p = require_project(project_id)
    a = p["analysis"]
    file_id = payload.get("file_id")
    question = str(payload.get("question") or "").strip()[:500]
    cfg = llm_config(payload)

    context = [
        f"Project: {p['name']}",
        f"Files: {a['file_count']}, functions: {a['function_count']}, classes: {a['class_count']}",
        f"Languages: " + ", ".join(f"{k} ({v})" for k, v in a["languages"].items()),
    ]
    if file_id:
        f = next((x for x in a["files"] if x["id"] == str(file_id)), None)
        if not f:
            raise HTTPException(404, "File not found.")
        explanation = (
            f"**{f['path']}** is a {f['language']} file. "
            f"It contains {len(f['functions'])} detected function(s), "
            f"{len(f['classes'])} class(es), and {len(f['imports'])} import/reference(s). "
        )
        if f["functions"]:
            explanation += "Functions detected: " + ", ".join(x["name"] for x in f["functions"][:12]) + ". "
        if f["classes"]:
            explanation += "Classes detected: " + ", ".join(x["name"] for x in f["classes"][:12]) + ". "
        if f["imports"]:
            explanation += "Imports/references: " + ", ".join(f["imports"][:12]) + ". "
        explanation += "This is a structural summary generated by static analysis, not a guarantee of runtime behavior."
        context += [
            f"File: {f['path']}",
            f"Language: {f['language']}",
            "Functions: " + (", ".join(x["name"] for x in f["functions"][:20]) or "none"),
            "Classes: " + (", ".join(x["name"] for x in f["classes"][:20]) or "none"),
            "Imports/references: " + (", ".join(f["imports"][:20]) or "none"),
        ]
        if f.get("content"):
            context.append("Source snippet:\n" + f["content"][:8000])
    else:
        explanation = (
            f"**{p['name']}** contains {a['file_count']} supported files, "
            f"{a['function_count']} detected functions and {a['class_count']} classes. "
            f"Languages: " + ", ".join(f"{k} ({v})" for k, v in a["languages"].items()) + ". "
            "The architecture labels are heuristic hints based on folder names and file types. "
            "The dependency graph shows resolvable local import hints; it may not capture dynamic/runtime relationships."
        )

    if question:
        explanation += f" Your question was: “{question}”."
        if cfg["enabled"]:
            system = (
                "You are a precise code analyst. Answer the question using only the provided "
                "structural facts and source snippet. Explain concrete responsibilities and how "
                "the detected pieces fit together, cite file paths, stay under 200 words, and say "
                "when something is uncertain. Never invent behavior you cannot see."
            )
            try:
                answer = llm_chat(cfg, [
                    {"role": "system", "content": system},
                    {"role": "user", "content": f"Question: {question}\n\nContext:\n" + "\n".join(context)},
                ], max_tokens=700)
                return {
                    "answer": answer, "mode": "llm", "model": cfg["model"],
                    "provider": cfg["baseUrl"], "local_summary": explanation,
                }
            except Exception as exc:
                reason = llm_error(exc)
                explanation += f" LLM provider unavailable ({reason}); showing the local structural summary."
                return {"answer": explanation, "mode": "local-static-analysis", "fallback": reason}
        explanation += " Answered from local structural facts only; enable an LLM provider in Settings for semantic interpretation."
    return {"answer": explanation, "mode": "local-static-analysis"}

@app.get("/api/projects/{project_id}/docs", response_class=PlainTextResponse)
def project_docs(project_id: str):
    p = require_project(project_id)
    a = p["analysis"]
    lines = [f"# {p['name']}", "", "## Project overview",
             f"- Files analyzed: {a['file_count']}",
             f"- Functions detected: {a['function_count']}",
             f"- Classes detected: {a['class_count']}", "",
             "## Language breakdown"]
    lines += [f"- {k}: {v} file(s)" for k,v in a["languages"].items()]
    lines += ["", "## Architecture hints"]
    lines += [f"- {x['name']}: {x['files']} matching file(s)" for x in a["architecture"]]
    lines += ["", "## File inventory"]
    lines += [f"- `{f['path']}` — {f['language']}; {len(f['functions'])} function(s), {len(f['classes'])} class(es)"
              for f in a["files"]]
    lines += ["", "> Generated using static analysis. Verify architectural and dependency interpretations."]
    return "\n".join(lines)

app.mount("/", StaticFiles(directory="frontend", html=True), name="frontend")
