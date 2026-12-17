import ast
import io
import os
import re
import zipfile
from collections import Counter
from pathlib import PurePosixPath

MAX_ARCHIVE_BYTES = 20 * 1024 * 1024
MAX_FILES = 1200
MAX_FILE_BYTES = 500_000
IGNORED_DIRS = {
    ".git", ".venv", "venv", "node_modules", "__pycache__", "dist",
    "build", ".next", ".idea", ".vscode", "coverage"
}
TEXT_EXTENSIONS = {
    ".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".go", ".rs", ".php",
    ".rb", ".html", ".css", ".scss", ".json", ".yml", ".yaml", ".toml",
    ".md", ".sql", ".sh", ".bat", ".xml"
}
LANGUAGE_MAP = {
    ".py": "Python", ".js": "JavaScript", ".jsx": "JavaScript",
    ".ts": "TypeScript", ".tsx": "TypeScript", ".java": "Java",
    ".go": "Go", ".rs": "Rust", ".php": "PHP", ".rb": "Ruby",
    ".html": "HTML", ".css": "CSS", ".scss": "SCSS", ".sql": "SQL"
}

def _safe_name(name: str) -> bool:
    p = PurePosixPath(name.replace("\\", "/"))
    return not p.is_absolute() and ".." not in p.parts and bool(p.parts)

def read_archive(raw: bytes):
    if len(raw) > MAX_ARCHIVE_BYTES:
        raise ValueError("ZIP is larger than the 20 MB MVP limit.")
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile:
        raise ValueError("That file is not a valid ZIP archive.")
    entries = []
    for info in zf.infolist():
        if info.is_dir():
            continue
        name = info.filename.replace("\\", "/")
        if not _safe_name(name):
            continue
        parts = PurePosixPath(name).parts
        if any(part in IGNORED_DIRS for part in parts):
            continue
        ext = PurePosixPath(name).suffix.lower()
        if ext not in TEXT_EXTENSIONS or info.file_size > MAX_FILE_BYTES:
            continue
        if len(entries) >= MAX_FILES:
            break
        try:
            data = zf.read(info)
            content = data.decode("utf-8", errors="replace")
        except Exception:
            continue
        if "\x00" in content[:2000]:
            continue
        entries.append({"path": name, "extension": ext, "content": content})
    if not entries:
        raise ValueError("No supported source or text files were found in this ZIP.")
    return entries

def _python_structure(content):
    result = {"functions": [], "classes": [], "imports": []}
    try:
        tree = ast.parse(content)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                result["functions"].append({"name": node.name, "line": node.lineno})
            elif isinstance(node, ast.ClassDef):
                result["classes"].append({"name": node.name, "line": node.lineno})
            elif isinstance(node, ast.Import):
                result["imports"].extend(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                result["imports"].append(node.module.split(".")[0])
    except (SyntaxError, ValueError):
        result["parse_error"] = True
    return result

def _generic_structure(content, ext):
    imports = []
    patterns = [
        r'import\s+([\w.]+)',
        r'from\s+([\w./-]+)\s+import',
        r'require\(["\']([^"\']+)["\']\)',
    ]
    for pattern in patterns:
        imports.extend(re.findall(pattern, content))
    funcs = re.findall(r'(?:function|def)\s+([A-Za-z_$][\w$]*)\s*\(', content)
    classes = re.findall(r'class\s+([A-Za-z_$][\w$]*)', content)
    return {"functions": [{"name": x, "line": None} for x in funcs[:100]],
            "classes": [{"name": x, "line": None} for x in classes[:100]],
            "imports": imports[:200]}

def analyze_entries(entries):
    paths = {e["path"] for e in entries}
    analyzed = []
    language_counts = Counter()
    all_functions = all_classes = 0
    for idx, entry in enumerate(entries):
        ext = entry["extension"]
        language = LANGUAGE_MAP.get(ext, "Other")
        language_counts[language] += 1
        structure = _python_structure(entry["content"]) if ext == ".py" else _generic_structure(entry["content"], ext)
        all_functions += len(structure["functions"])
        all_classes += len(structure["classes"])
        analyzed.append({
            "id": str(idx), "path": entry["path"], "extension": ext,
            "language": language, "size": len(entry["content"].encode("utf-8")),
            "content": entry["content"], "functions": structure["functions"],
            "classes": structure["classes"], "imports": structure["imports"],
            "parse_error": structure.get("parse_error", False)
        })
    # Resolve local import hints to likely project files.
    edges = []
    by_stem = {}
    for f in analyzed:
        stem = PurePosixPath(f["path"]).stem.lower()
        by_stem.setdefault(stem, []).append(f["id"])
    for f in analyzed:
        for imp in f["imports"]:
            candidate = str(imp).replace(".", "/").split("/")[-1].lower()
            for target_id in by_stem.get(candidate, []):
                if target_id != f["id"]:
                    edges.append({"source": f["id"], "target": target_id, "label": "imports"})
    nodes = []
    for f in analyzed:
        nodes.append({"id": f["id"], "label": PurePosixPath(f["path"]).name,
                      "path": f["path"], "language": f["language"]})
    return {
        "files": analyzed,
        "languages": dict(language_counts),
        "file_count": len(analyzed),
        "function_count": all_functions,
        "class_count": all_classes,
        "edges": edges[:2500],
        "nodes": nodes,
    }

def classify_architecture(files):
    paths = [f["path"].lower() for f in files]
    labels = []
    rules = [
        ("Frontend", ("frontend/", "client/", "src/components", ".jsx", ".tsx", ".html", ".css")),
        ("Backend", ("backend/", "server/", "api/", "routes/", ".py", ".java", ".go")),
        ("Database", ("models/", "schema", "migration", ".sql", "repository")),
        ("Configuration", (".env", "config", "docker", "requirements", "package.json", "pom.xml")),
        ("Tests", ("test", "spec"))
    ]
    for label, needles in rules:
        count = sum(1 for p in paths if any(n in p for n in needles))
        if count:
            labels.append({"name": label, "files": count})
    return labels
