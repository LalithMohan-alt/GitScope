import json
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parents[2] / "codeatlas.db"

def connect():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    with connect() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS projects (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL,
            analysis_json TEXT NOT NULL
        )""")

def save_project(project_id, name, created_at, analysis):
    with connect() as con:
        con.execute("INSERT INTO projects VALUES (?, ?, ?, ?)",
                    (project_id, name, created_at, json.dumps(analysis)))

def list_projects():
    with connect() as con:
        rows = con.execute("SELECT id,name,created_at FROM projects ORDER BY created_at DESC").fetchall()
        return [dict(r) for r in rows]

def get_project(project_id):
    with connect() as con:
        row = con.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
        if not row:
            return None
        data = dict(row)
        data["analysis"] = json.loads(data.pop("analysis_json"))
        return data
