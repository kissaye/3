# Campus Governance Demo (Product Prototype)

This project delivers a product prototype of the system, running locally with a unified FastAPI backend and static frontend pages.

## What You Get
- Phase 1: Data model for budget / expense / execution rate, data dictionary, sample data generator
- Phase 2: Lightweight multimodal stub + interactive graph visualization (PyVis)
- Phase 3: Rule engine (template fallback + optional AI client stub)
- Phase 4: Digital twin + analytics pipeline
- Phase 5: Local multimodal processing (image/audio metadata extraction)
- Product mode: SQLite storage + role-based views + JSON rule output + multi-page frontend

## Folder Structure
- `src/` Python source code
- `frontend/` Static frontend pages (Home / ProjectCenter / AuditFlow / DataGovernance / AI)
- `docs/` Documentation (rules + data dictionary)
- `configs/` Config files (thresholds, ratios, API placeholders)
- `data/` Generated CSV outputs and SQLite DB
- `reports/` Graph HTML output + rule engine report

## Documentation
- System manual (CN): `docs/系统功能说明书.md`
- Slimming checklist (CN): `docs/项目瘦身与保留清单.md`
- PPT outline for Canva (CN): `docs/答辩PPT大纲_可画版.md`

## How To Run (Integrated Frontend + Backend)
1. Install Python (3.9+ recommended)
2. Install dependencies:

```bash
pip install -r requirements.txt
```

3. Generate/refresh data:

```bash
python src/main.py
```

4. Or run a specific phase:

```bash
python src/main.py --phase 1
python src/main.py --phase 2
python src/main.py --phase 3
python src/main.py --phase 5
```

5. Start server (serves API + frontend):

```bash
python src/api_server.py
```

6. Open pages:
- Home: `http://127.0.0.1:8000/`
- Project Center: `http://127.0.0.1:8000/ProjectCenter.html`
- Audit Flow: `http://127.0.0.1:8000/AuditFlow.html`
- Data Governance: `http://127.0.0.1:8000/DataGovernance.html`
- AI Decision Page: `http://127.0.0.1:8000/bigModel/AIpudding.html`
- Health: `http://127.0.0.1:8000/api/health`
- WhoAmI: `http://127.0.0.1:8000/api/auth/whoami`

## Clean Regeneration
If you encounter ID conflicts or want a fresh dataset:

```bash
python src/main.py --clean
```

## Product-Prototype Features
- SQLite storage: data loaded into `data/app.db`
- Rule output JSON: `reports/rule_engine_report.json`
- Audit workflow: create cases, update status, audit logs
- Data import/export: replace tables via CSV, export as CSV
- Config center: edit YAML rules/thresholds via frontend pages + APIs

## Phase 5 Multimodal Usage
- In Project Center, upload files and link them to an Expense ID
- Files are saved under `data/uploads/<expense_id>/`
- Evidence rows are appended to `data/multimodal_evidence.csv`
- Batch processing is available with `python src/main.py --phase 5`

## Multimodal AI Enrichment (Optional)
- Uses text-only prompts from extracted metadata (no real vision/audio inference yet)
- Enable in `configs/app_config.yaml` under `multimodal_ai`

## AI Usage (Default: Hybrid)
Default is a **hybrid** setup:
- Rule/Risk (text): **ZhipuAI** `glm-4.7-flash` via env `ZHIPU_API_KEY`
- Multimodal/Vision (images/vouchers): **NVIDIA NIM** `meta/llama-4-maverick-17b-128e-instruct` via env `NVIDIA_API_KEY`

Set environment variable (Windows CMD):

```bash
set ZHIPU_API_KEY=YOUR_KEY_HERE
set NVIDIA_API_KEY=YOUR_KEY_HERE
```

Set environment variable (PowerShell):

```powershell
$env:ZHIPU_API_KEY="YOUR_KEY_HERE"
$env:NVIDIA_API_KEY="YOUR_KEY_HERE"
```

Or create a local file `.env.local` (recommended for demo machines), then run `.\scripts\run_backend.ps1`:

- Template: `.env.local.example`
- Loaded automatically by: `scripts/run_backend.ps1`

If you accidentally started multiple servers (or the port is occupied), use:

```powershell
.\scripts\run_backend.ps1 -KillExisting
```

## Reset / Regenerate Demo Data
To delete the current demo dataset (e.g., 148 projects) and regenerate a fresh one from `configs/app_config.yaml`:

```powershell
.\scripts\reset_demo_data.ps1
```

Optional: keep a local backup under `archive_unused/reset_backup_*`:

```powershell
.\scripts\reset_demo_data.ps1 -Backup
```

If you want to switch to an OpenAI-compatible provider (NVIDIA NIM / OpenAI / DeepSeek etc.):
1. Change `configs/app_config.yaml` in `rule_engine` / `risk_ai` / `multimodal_ai` / `vision_ai`
2. Replace these 3 fields:
- `api_key_env`
- `endpoint`
- `model`
3. Restart backend or call config reload API

Quick diagnosis:

```bash
python src/test_api.py
```

If you see proxy errors like `127.0.0.1:9` on Windows CMD, clear proxy vars in current terminal:

```bash
set HTTP_PROXY=
set HTTPS_PROXY=
set ALL_PROXY=
```

## Switch AI Providers (In-App)
The backend supports switching providers via API (and AI page UI):
- `GET /api/ai/providers`
- `POST /api/ai/providers/switch`
  - Preset: `{ "profile": "hybrid" | "zhipu" | "nvidia" }`
  - Per-module: `{ "rule_profile": "zhipu|nvidia|off", "multimodal_profile": "nvidia|off" }`

To use NVIDIA NIM, set env var:

```powershell
$env:NVIDIA_API_KEY="YOUR_KEY_HERE"
```

## Notes
- Phase 5 supports image (png/jpg) and audio (wav) without external APIs.
- API integration is optional and disabled by default (`dry_run`).

## Optional API Key Auth (Write APIs)
- Config path: `configs/app_config.yaml -> security`
- `auth_required: false` (default): local demo mode, headers like `x-role` still work
- `auth_required: true`: write APIs require `x-api-key`
- Demo keys are provided in config for local testing and should be replaced before delivery

## New Endpoints & Files (2026-03)
- Project PDF report export: `GET /api/projects/{pid}/report/pdf`
- Chain verification:
  - `GET /api/chain/verify`
  - `GET /api/chain/expense/{expense_id}`
- New table/CSV:
  - SQLite table: `audit_chain_event`
  - CSV export: `data/audit_chain_event.csv`
- New sample dataset:
  - `data/projects_varied_risk_demo.csv`
- New docs:
  - `docs/项目PDF报告格式规范.md`
  - `docs/后端答辩高频问题.md`

## Smoke Test
Run quick endpoint checks after startup:

```bash
python src/smoke_check.py --base-url http://127.0.0.1:8000
python src/smoke_check.py --base-url http://127.0.0.1:8000 --api-key DEMO_AUDITOR_KEY --with-write
```

## Workflow Upgrade (2026-03)
- Added project-type aware workflow profiles (`research_competition`, `infrastructure`, `operations`)
- New endpoint: `GET /api/workflow/plan/{project_id}`
- SLA due date now supports profile-based stage SLA days

## Knowledge-Enhanced AI Rule Engine (RAG-lite)
- Added lightweight domain knowledge retrieval from `configs/knowledge_base.yaml`
- Rule engine now injects retrieved references into prompt and returns `knowledge_trace`
- Relevant endpoint: `POST /api/rule_engine` (response now includes workflow context + knowledge trace)

## Knowledge Base Operations (Step 1 Completed)

### Build KB from raw files
Place policy/rule files in `data/knowledge_raw`, then run:

```bash
python src/build_knowledge_base.py --input-dir data/knowledge_raw --output configs/knowledge_base.yaml
```

Supported raw formats:
- `.txt`
- `.md`
- `.docx`
- `.pdf` (requires `pypdf`)
- `.csv` (recommended fields: `title,content,category,tags,applies_to,source`)

### New API endpoints
- `GET /api/knowledge/stats`
  - Return knowledge base size, category distribution, applies_to distribution.
- `POST /api/knowledge/retrieve`
  - Body: `{ "query": "...", "top_k": 4, "min_score": 2 }`
- `POST /api/knowledge/upload`
  - Multipart upload one raw file into `data/knowledge_raw`.
- `POST /api/knowledge/rebuild`
  - Body: `{ "input_dir": "data/knowledge_raw", "output": "configs/knowledge_base.yaml", "replace": false }`

### Quick check
```bash
python -c "import requests;print(requests.get('http://127.0.0.1:8000/api/knowledge/stats').status_code)"
python -c "import requests;print(requests.post('http://127.0.0.1:8000/api/knowledge/retrieve',json={'query':'预算执行率偏低并且凭证缺失如何处理','top_k':4}).json())"
```

## Rule Explainability Upgrade (Step 2)
- `POST /api/rule_engine` now returns:
  - `rule_confidence_score`
  - `rule_confidence_level`
  - `rule_confidence_detail`
- Confidence combines:
  - output structure completeness
  - actionable steps richness
  - risk/evidence coverage
  - knowledge hit coverage

## Workflow Subprofiles & Evidence Linkage (Step 3)
- Added subprofiles:
  - `research_special_funds`
  - `equipment_procurement`
  - `infrastructure_renovation`
  - `operations_high_frequency`
- `workflow_plan` now includes:
  - `required_voucher_types`
  - `required_multimodal_types`
  - `evidence_requirements`
- New endpoint:
  - `GET /api/workflow/evidence_check/{project_id}?profile_id=...`
- `POST /api/rule_engine` now returns `workflow_evidence_check` and profile-level evidence status.
