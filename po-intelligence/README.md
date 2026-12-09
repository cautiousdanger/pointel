# PO Intelligence & RFP Capability Assessment

Internal platform to extract structured data from Purchase Order PDFs (**local Ollama only**), search historical POs, answer employee questions from database rows, and compare RFP requirements against past work.

**Confidentiality:** Never call external AI APIs. All LLM/embedding calls go to a local Ollama instance via `OLLAMA_BASE_URL`.

---

## Quick start (all services)

```powershell
cd po-intelligence
Copy-Item .env.example .env   # if needed; adjust ports
docker compose up --build
```

Current non-default host ports (see `.env`):

| Service | URL |
|---------|-----|
| Frontend | http://localhost:3100 |
| Backend API | http://localhost:8100 |
| API docs | http://localhost:8100/docs |
| pgAdmin | http://localhost:5051 |
| Postgres | `localhost:15432` |

Ollama must run on the host. Backend reaches it at `OLLAMA_BASE_URL` (default `http://host.docker.internal:11434`).

Suggested models:

```powershell
ollama pull qwen3:14b
ollama pull nomic-embed-text
# optional vision / compare models
ollama pull qwen3-vl:8b
ollama pull gemma3:27b
ollama pull mistral-small3.2:24b
```

---

## Phase summary

| Phase | Status | What |
|-------|--------|------|
| 1 Setup | Done | Compose, Alembic schema, seed categories, health |
| 2 Extraction POC | Done | CLI extract/compare, OCR, LLM passes, Excel |
| 3 Ingestion | Done | Dedup, logs, review queue, bulk resume + dead letter |
| 4 API | Done | POs, documents, review, categories, logs, jobs |
| 5 Frontend | Done | Dashboard, search, detail, review, upload, categories |
| 6 Chatbot | Done | Question → JSON filter → SQL → phrase from rows |
| 7 RFP match | Done | Requirements table + Excel + disclaimer |
| 8 SharePoint | Stubs + docs | Local folder connector + Graph stub + ERP notes |

---

## Phase 2 — Extraction CLI

Place PDFs in `samples/` (gitignored).

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
# ensure Ollama is running
python -m app.cli extract ..\samples --out ..\out
python -m app.cli compare ..\samples --truth ..\samples\ground_truth.json --out ..\out\compare
```

Outputs: per-PDF JSON + `extractions.xlsx` (sheets `PO_Master`, `Line_Items`, `Review_Needed`).

---

## Phase 3 — Database ingestion

```powershell
python -m app.cli ingest ..\samples --resume
```

Resume state: `.ingest_state.json`; failures: `dead_letter.json`.

Worker (Compose service `worker` or locally):

```powershell
python -m app.workers.runner
```

---

## Phase 4–7 — API & UI (+ download mix)

- Upload **PDF / Word (.docx) / images** via **Upload** → job queued → worker extracts → **results table** with **Excel / Word / CSV** download
- **PO Search** filters + table + export matching rows (Excel / Word / CSV)
- **PO Detail** with line items, PDF viewer, and download buttons
- **Review** edit/approve
- **Chat**: natural language → DB rows only (`No matching records found.` when empty)
- **RFP**: paste text → Exact/Partial/Related/No evidence + Excel export  
  Disclaimer always shown: historical POs do **not** prove eligibility

Export endpoints:
- `GET /api/pos/{id}/export?format=xlsx|docx|csv`
- `GET /api/pos/export?format=xlsx|docx|csv&customer=...`

---

## Phase 8 — SharePoint & ERP

See [docs/SHAREPOINT_AND_ERP.md](docs/SHAREPOINT_AND_ERP.md).

- `LocalFolderConnector` for development
- `GraphSharePointConnector` stub (Sites.Selected, delta query)
- ERP: iframe or widget + Entra ID OIDC (auth stub ready to replace)

---

## Tests

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
pytest -q
```

Core coverage: validator, deduplicator, classifier rules, filter→SQL, config/auth.

---

## pgAdmin

1. Open http://localhost:5051  
2. Login with `PGADMIN_*` from `.env`  
3. Server host `postgres` (in Docker) or `localhost` / port `15432` from host  
4. Database `po_intelligence` — confirm tables + `SELECT name FROM technology_category`

---

## Hard rules (enforced in design)

- Local Ollama only; model names from config
- Missing fields stored as `NULL` — never invented
- LLM never writes/executes SQL — returns JSON filters only
- Chat answers only from returned rows
- RFP eligibility disclaimer always visible
- No secrets in code (`.env` / `.env.example`)
