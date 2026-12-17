# GitScope

A local-first code intelligence application. Upload a ZIP project and get:
- a visual intelligence console with health index, KPI cards and signal panels
- a searchable/filterable file explorer with a four-tab file inspector
- Python function/class/import extraction and structural metrics
- heuristic import/dependency links and an interactive topology map
- explainable file-role classification, anomaly detection and similarity clusters
- plain-language explanations and a downloadable technical brief
- local ML helpers for file classification, anomaly detection, and file similarity

## Quick start (Windows)
1. Install Python 3.10+.
2. Extract this folder.
3. Double-click `run.bat`.
4. Open http://127.0.0.1:8000

Or run manually:
```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn backend.app.main:app --reload
```

If `py -3` reports “No suitable Python runtime found”, use an installed runtime shown by `py -0`, for example:
```powershell
py -V:Astral/CPython3.12.16 -m venv .venv
```
`run.bat` now tries this fallback automatically.

## Try it
Upload `sample_project.zip` (included separately in the project folder) or create a ZIP of your own source project.

Press `1`–`5` anywhere outside a text field to switch views: `1` Overview, `2` Architecture map, `3` File explorer, `4` Intelligence, `5` Technical brief. The sidebar keycaps show the shortcut for each view.
The analyzer never executes uploaded code. It ignores common generated folders, limits file count and archive size, and rejects unsafe archive paths.

## Application surfaces
- **Overview** — health index, language donut, architecture hints, signal grid, mini topology map and Ask GitScope. Click any KPI card to inspect the underlying files, functions, classes, import links, line counts or health checks.
- **Architecture map** — adaptive SVG constellation with all nodes fitted into view, curved import links, search, language filtering, fit control, node inspector and an import ledger.
- **File explorer** — search, role filter and sorting; inspector tabs for Code, Structure, ML insights and Relations.
- **Intelligence** — quality checks, classification distribution, complexity hotspots, anomaly reasons and similarity clusters.
- **Technical brief** — generated report rendered as clean, readable prose (headings, lists, inline code and notes). A prompt at the bottom offers the Markdown source; use **Download .md** or **View raw .md** when you need the original file.

## Current MVP boundaries
- Python gets deeper structural parsing through Python's built-in AST.
- JavaScript/TypeScript/Java are identified and receive lightweight import/reference extraction; this is not a full compiler.
- Dependency edges are best-effort static hints, not proof of runtime calls.
- The "AI insight" panel currently uses local explainability templates so the app works without paid API keys. An LLM adapter can be added as a separate provider integration.
- Automated architecture classification is heuristic and should be reviewed by a developer.
- Private source code stays on the machine running this server unless you deliberately deploy it or add an external AI provider.

## API
- `POST /api/projects/upload` — upload a ZIP
- `GET /api/projects` — list analyzed projects
- `GET /api/projects/{project_id}` — project summary
- `GET /api/projects/{project_id}/files` — file index
- `GET /api/projects/{project_id}/files/{file_id}` — file content
- `GET /api/projects/{project_id}/graph` — graph nodes and edges
- `GET /api/projects/{project_id}/symbols` — compact file/function/class index for overview detail panels
- `GET /api/projects/{project_id}/insights` — health score, quality checks, classifications, hotspots, anomalies and similarities
- `GET /api/projects/{project_id}/files/{file_id}/insights` — per-file role, features, anomaly, similar files and import relations
- `POST /api/projects/{project_id}/explain` — explain project or a file
- `GET /api/projects/{project_id}/docs` — generated Markdown documentation
- `GET /health` — health check

## Local ML helpers
The `backend/app/ml/` package contains dependency-free helpers used for local analysis:
- `feature_extractor.py` — structural/token features from analyzed files
- `file_classifier.py` — file-role classification with heuristic fallback and optional trained JSON model
- `anomaly_detector.py` — explainable outlier/anomaly hints across a project
- `similarity_engine.py` — token + feature based similar-file search

`ml_data/file_classification_dataset.csv` is a small starter dataset. To train an optional model artifact into `ml_models/`:

```powershell
python -c "from backend.app.ml.file_classifier import train_from_csv; print(train_from_csv()['trained_rows'])"
```

If no trained artifact exists (the default), classification uses deterministic heuristics.

## Next production upgrades
1. Add Tree-sitter grammars for robust multi-language parsing.
2. Add GitHub OAuth/import with explicit repository permissions.
3. Add optional LLM providers with redaction, consent and rate limits.
4. Add background jobs for large repositories.
5. Add tests, authentication, quotas and deployment hardening before public launch.
