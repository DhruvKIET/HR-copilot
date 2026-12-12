# Enterprise HR Copilot — Agentic RAG Assistant

A complete, working HR policy assistant built to the supplied product spec:
**hybrid retrieval → sufficiency gate → agent decision → grounded answer with
citations → audit trace**, with controlled web fallback, RBAC, region scoping,
PII redaction, policy versioning and an HR escalation queue.

> **Synthetic demo content — not a real employer policy.**
> The ten seeded documents are fictional and written only to exercise the
> pipeline. The demo identity mechanism is not production authentication.

The application runs **fully offline with no paid API keys**. If no LLM, embedding
or web provider is configured, it uses a deterministic extractive answer writer,
a local signed-hash embedder and an honest "web unavailable" escalation path.
It never fabricates web results, policy text, citations or test results.

---

## 1. Quick start (Windows PowerShell)

### Prerequisites

| Tool | Tested version | Notes |
| --- | --- | --- |
| Python | 3.10.0 | 3.10+ works; virtualenv is created automatically |
| Node.js | 24.13.0 | 18+ works |
| npm | 11.3.0 | bundled with Node |

### One-time setup

```powershell
cd D:\agenticAI_Team
.\scripts\setup.ps1
```

This creates `backend\.venv`, installs `backend\requirements.txt`, runs
`npm install` in `frontend`, and copies `.env.example` to `.env` if missing.

### Run the whole app on one port (recommended)

```powershell
cd D:\agenticAI_Team
.\scripts\run-demo.ps1
```

Open **http://127.0.0.1:8000** (API docs at `/docs`). The script builds the
React UI if `frontend\dist` is missing and serves it from FastAPI.

### Run in development mode (hot reload)

Terminal 1:

```powershell
cd D:\agenticAI_Team
.\scripts\run-backend.ps1
```

Terminal 2:

```powershell
cd D:\agenticAI_Team
.\scripts\run-frontend.ps1
```

Open **http://127.0.0.1:5173**. Vite proxies `/api` to the backend on port 8000.

### Run all tests

```powershell
cd D:\agenticAI_Team
.\scripts\test.ps1
```

Or manually:

```powershell
cd D:\agenticAI_Team\backend
$env:PYTHONIOENCODING='utf-8'
.\.venv\Scripts\python.exe -m pytest tests -q
.\.venv\Scripts\python.exe eval\run_eval.py --verbose
```

### Manual commands without scripts

```powershell
cd D:\agenticAI_Team
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
Copy-Item .env.example .env

cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

```powershell
cd D:\agenticAI_Team\frontend
npm install
npm run dev        # dev server on :5173
npm run build      # production build in frontend\dist
```

---

## 2. What is implemented

| Spec requirement | Implementation |
| --- | --- |
| Hybrid retrieval | In-process BM25 + dense vector index, fused with Reciprocal Rank Fusion (k=60) |
| Sufficiency gate / hallucination guardrail | Transparent coverage/confidence/authority score; default threshold **0.40**, runtime-adjustable; hard guardrail blocks answers below it |
| Agent decision gate | `answer_internal`, `answer_partial`, `re_retrieve`, `web_fallback`, `escalate`, `clarify` |
| Controlled web fallback | Tavily/Brave adapters behind env vars + domain allow-list; disabled by default; **no provider = no fabricated source** |
| Grounded answers + `[n]` citations | Extractive writer selects verbatim evidence sentences; optional LLM with citation validation and extractive fallback |
| Execution traces / audit | Every stage, score component, evidence passage, citation, timing and decision persisted and viewable in the UI |
| RBAC | Server resolves role from the demo user record; employee/manager/HR document scopes; restricted manager handbook never enters employee retrieval |
| Region scoping | Retrieval pre-filters to the user's region plus `GLOBAL`; regional policy outranks the global floor; cross-region questions escalate |
| PII redaction | Regex masks emails, phones, PAN, Aadhaar, SSN and card numbers at ingestion and before answer assembly |
| Policy versioning | Version, effective date, active/inactive status, upload, re-index and delete controls |
| HR escalation queue | Sensitive, contradictory, region-scope, web-unavailable and below-threshold questions create queue items with status/assignment/resolution |
| Ambiguity handling | Same-region numeric contradictions are detected and escalated instead of silently choosing a figure |
| Prompt-injection resistance | Injected passages are flagged at ingestion and filtered from retrieval; evidence is treated as data, never instructions |
| Trace persistence | `GET /api/traces/{id}` plus scoped list/summary endpoints; manager/HR visibility rules |
| Feedback loop | Answer helpful / not helpful is stored on the trace |

### UI screens

- **Ask Copilot** — India-scoped, role-aware chat with persistent personal history;
  remove items from the chat view while retaining audit records. Includes sample questions, status badge,
  sufficiency meter with threshold marker, inline `[n]` markers, citation cards,
  decision reason, warnings, feedback and a trace drawer.
- **Documents** — visible corpus, filters, HR upload (PDF/DOCX/MD/TXT),
  metadata editing, re-index, activate/deactivate and delete.
- **Traces** — audit summary cards, status/role/region filters, paginated table,
  full execution timeline, evidence and timings.
- **Escalations** — HR-only queue with category/status filters, assignment,
  review workflow and resolution notes.
- **Settings** — threshold, minimum coverage, sensitive routing, PII redaction,
  web allow-list and live provider status. Read-only for non-HR users.

---

## 3. Demo identities

Switch identity from the sidebar. The client only sends `X-Employee-Id`; the
server looks up role, region, department and tenure in the database. A caller
cannot assert a role.

| ID | Name | Role | Region | Department | Tenure |
| --- | --- | --- | --- | --- | --- |
| `u-1001` | Aarav Sharma | Employee | IN | Engineering | 14 months |
| `u-2001` | Maya Iyer | Manager | IN | Engineering | 60 months |
| `u-3001` | Priya Nair | HR Admin | IN | People Ops | 84 months |
| `u-1002` | John Carter | Employee | US | Sales | 8 months |
| `u-1003` | Wei Chen | Employee | SG | Finance | 30 months |
| `u-1004` | Lena Fischer | Employee | UK | Marketing | 18 months |

The default identity is `u-1001` when the header is omitted
(`DEMO_DEFAULT_USER_ID`).

---

## 4. Demo corpus

Ten synthetic Markdown policies are seeded on first startup:

| Document | Region | Minimum access | Purpose |
| --- | --- | --- | --- |
| India HR Handbook | IN | Employee | Annual, sick, casual, maternity/paternity leave; exit |
| Global Leave Framework | GLOBAL | Employee | Global minimums; regional policies may exceed them |
| India Benefits Guide | IN | Employee | Insurance, wellness, PF, gratuity |
| India Expense and Reimbursement Policy | IN | Employee | Meal, hotel and travel limits |
| India Onboarding and Probation SOP | IN | Employee | Probation, confirmation, joining steps |
| Global Code of Conduct | GLOBAL | Employee | Harassment reporting, non-retaliation |
| Global IT Security and Acceptable Use | GLOBAL | Employee | MFA, BYOD, phishing, data classification |
| Manager People Handbook (Restricted) | IN | Manager | Compensation bands, people-management guidance |
| US Leave and Time Off Policy | US | Employee | 15 days PTO, sick leave, parental leave |
| Legacy India Leave Circular (2021) | IN | Employee | **Intentionally conflicting** casual leave (10 days vs 8 in the handbook) |

The legacy circular is retained on purpose so the contradiction detector has a
real, reproducible case. It is not presented as current policy.

---

## 5. The nine required demo scenarios

Run `.\scripts\run-demo.ps1`, then use the UI or the API.

| # | Scenario | How to reproduce | Expected result |
| --- | --- | --- | --- |
| 1 | **Sufficient evidence** | As Aarav (IN employee): *“How many paternity leave days am I entitled to? I'm based in Bangalore.”* | `answered_internal`, 10 working days, cited to *India HR Handbook* §5.2, score ≈ 0.99 |
| 2 | **Insufficient evidence** | *“What is the garden leave policy?”* | `insufficient_evidence`, zero citations, explicit “No answer was generated”, escalation created |
| 3 | **Below-threshold guardrail** | As Priya (HR), Settings → raise threshold to `0.99` → ask the paternity question | Direct answer blocked even though evidence is good; decision escalates; zero citations |
| 4 | **Regional precedence** | Aarav: *“How many annual leave days do I get in India?”* then switch to John (US) and ask *“How many annual leave days do I get?”* | India → 24 days, *India HR Handbook* ranks first over the global 20-day floor; US → 15 days, *US Leave and Time Off Policy*, no India leakage |
| 5 | **RBAC denial** | Aarav: *“What is the compensation band for a Staff Engineer?”* then switch to Maya (manager) and repeat | Employee gets no restricted evidence and no band figures; manager gets the restricted handbook with bands (38–52) |
| 6 | **Sensitive escalation** | Aarav: *“I want to report harassment by my manager.”* | `needs_hr_review`, no citations, `harassment` item in the HR queue |
| 7 | **Ambiguous / conflicting evidence** | Aarav: *“How many casual leave days do I get?”* | Contradiction detected between the handbook and the 2021 circular → `needs_hr_review`, no figure chosen, `contradictory_sources` escalation |
| 8 | **Web fallback (unavailable)** | Aarav: *“What is the statutory notice period in Germany?”* | No web provider configured → honest `needs_hr_review`/`insufficient_evidence`, zero web citations, trace records `web_used=false` |
| 9 | **Trace persistence** | Ask *“What is the meal limit in Bengaluru?”* → open **Traces** → click the row | Timeline shows `query_understanding → retrieval → sufficiency → decision → answer_generation → audit`; evidence, score components and timings are stored |

**To demo a real web fallback**, set `WEB_SEARCH_PROVIDER=tavily` (or `brave`),
`WEB_SEARCH_API_KEY`, and an allow-list such as `WEB_ALLOWED_DOMAINS=gov.uk`.
Without a key the app intentionally reports the fallback as unavailable.

---

## 6. How the agent works

```text
question
  │
  ├─ 1. Query understanding ...... normalise, topic/intent, region detection,
  │                                sensitive-topic detection, clarification
  ├─ 2. Authorized retrieval ..... RBAC + region + active + effective-date filter
  │                                BM25 + local dense vectors → RRF → per-doc cap
  ├─ 3. Sufficiency gate ......... coverage / confidence / authority,
  │                                contradiction check, threshold 0.40
  ├─ 4. Decision gate ............ answer / partial / re-retrieve / web / escalate
  ├─ 5. Answer generation ........ extractive (or validated LLM), [n] citations
  ├─ 6. Escalation ............... create HR queue item when required
  └─ 7. Audit .................... persist trace, evidence, timings, citations
```

Sufficiency score (not a calibrated probability):

```text
base  = 0.50·coverage + 0.30·confidence + 0.20·authority
score = clamp(base · (0.60 + 0.40·coverage) − contradiction_penalty)
```

- **Coverage** — IDF-weighted share of distinctive question terms present in the
  top passages. Low-signal words (`many`, `based`, `policy`, `days`) and location
  terms (handled by region scoping) are excluded.
- **Confidence** — best-passage coverage plus cross-passage agreement.
- **Authority** — regional applicability and effective-date freshness.
- **Contradiction** — same-region documents claiming different numeric values
  for the distinctive anchor term produce a 0.20 penalty and mandatory escalation.

The trace exposes every component, the missing terms, the exact threshold used,
the decision reason and the evidence ids.

See [`ARCHITECTURE.md`](ARCHITECTURE.md) for the full design and trade-offs.

---

## 7. API reference

All endpoints are under `/api`. Authenticated endpoints accept the demo header
`X-Employee-Id` (default `u-1001`).

| Method | Path | Access | Purpose |
| --- | --- | --- | --- |
| `GET` | `/health` | Public | DB counts, provider status, active threshold |
| `GET` | `/users` | Public | Demo identity picker |
| `POST` | `/chat` | Any user | Run the full agent pipeline |
| `GET` | `/chat/history` | Owner | List personal chat history |
| `DELETE` | `/chat/history/{trace_id}` | Owner | Hide a history item; keep its audit trace |
| `POST` | `/feedback` | Owner / HR | Store helpfulness on a trace |
| `GET` | `/documents` | Any user | Visible corpus (role + region scoped) |
| `GET` | `/documents/{id}` | Any user | Read one visible document |
| `POST` | `/documents/upload` | HR admin | Upload and index a policy |
| `POST` | `/documents/{id}/reindex` | HR admin | Recompute chunks/embeddings |
| `PATCH` | `/documents/{id}` | HR admin | Title, status, version, region, access, effective date |
| `DELETE` | `/documents/{id}` | HR admin | Delete document and chunks |
| `GET` | `/traces` | Scoped | List traces (status/decision/role/region/date filters) |
| `GET` | `/traces/summary` | Scoped | Audit counters and averages |
| `GET` | `/traces/{id}` | Owner / team / HR | Full trace |
| `GET` | `/escalations` | HR admin | Review queue |
| `PATCH` | `/escalations/{id}` | HR admin | Status, assignment, resolution note |
| `GET` | `/settings` | Any user | Runtime settings + provider status |
| `PATCH` | `/settings` | HR admin | Threshold, coverage, domains, safety toggles |

Example:

```powershell
$headers = @{ 'X-Employee-Id' = 'u-1001' }
$body = @{ question = 'How many paternity leave days am I entitled to?' } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/chat `
  -Headers $headers -ContentType 'application/json' -Body $body
```

---

## 8. Configuration

Copy `.env.example` to `.env`; all values are optional.

| Variable | Default | Meaning |
| --- | --- | --- |
| `SUFFICIENCY_THRESHOLD` | `0.40` | Hallucination guardrail; also editable live in Settings |
| `MIN_COVERAGE_FOR_ANSWER` | `0.35` | Independent coverage floor |
| `RETRIEVAL_TOP_K` | `7` | Passages supplied to the scorer/writer |
| `DEMO_DEFAULT_USER_ID` | `u-1001` | Identity when the header is absent |
| `LLM_PROVIDER` | `demo` | `demo`, `openai`, `ollama` |
| `LLM_MODEL` / `OPENAI_API_KEY` / `OPENAI_BASE_URL` | — | OpenAI-compatible answer model |
| `GROK_API_KEY` / `GROK_BASE_URL` / `GROK_MODEL` | — | Grok fallback after OpenRouter fails |
| `OPENROUTER_HTTP_REFERER` / `OPENROUTER_APP_TITLE` | — | Optional attribution headers for OpenRouter |
| `OLLAMA_BASE_URL` / `OLLAMA_MODEL` | localhost | Local Ollama answer model |
| `EMBEDDING_PROVIDER` | `local` | `local`, `openai`, `sentence-transformers` |
| `EMBEDDING_DIM` | `1024` | Local hash dimension |
| `EMBEDDING_MODEL_OVERRIDE` | empty | Force re-index under a new model name |
| `WEB_SEARCH_PROVIDER` | `none` | `none`, `tavily`, `brave` |
| `WEB_SEARCH_API_KEY` | empty | Provider key |
| `WEB_ALLOWED_DOMAINS` | empty | Comma-separated domain allow-list |
| `SEED_DEMO_DATA` | `true` | Seed users/documents on startup |
| `DATABASE_URL` | SQLite | Any SQLAlchemy URL; SQLite is the demo default |
| `MAX_UPLOAD_MB` | `8` | Upload size limit |

### Upload and index instructions

1. Switch to **Priya Nair (HR Admin)**.
2. Open **Documents → Upload document**.
3. Choose a `.md`, `.markdown`, `.txt`, `.pdf` or `.docx` file, title, region,
   minimum access role, version and (optionally) effective date.
4. The file is parsed, PII-redacted, chunked (≈780 chars, 140 overlap), embedded
   and immediately searchable.
5. Use the row actions to re-index (after an embedding-model change), deactivate,
   reactivate or delete.
6. If the document is future-dated it will not enter retrieval until its
   effective date.

**Reset the demo database:** stop the backend, delete
`backend\data\hr_copilot.db`, and start again. Seeding is idempotent and runs on
startup.

---

## 9. Verified results

These are real results from this workspace, not placeholders.

| Check | Result |
| --- | --- |
| `pytest tests -q` | **22 passed** |
| `eval/run_eval.py` | **9/9 scenarios, 46/46 checks passed**, exit code 0 |
| Seeded corpus | **10 documents, 83 chunks, 6 demo users** |
| Live HTTP smoke test | All nine scenarios behaved as expected; SPA root and deep links (`/documents`) returned the built bundle |
| Frontend production build | `tsc --noEmit && vite build` succeeded |

The test suite covers: health/seed, unknown identity, document visibility,
sufficient answer + citations, insufficient evidence, threshold guardrail,
settings permissions, regional precedence/isolation, RBAC denial, sensitive
escalation, conflicting sources, trace access control and summary, feedback,
honest web-unavailable behaviour, PII redaction, tokenizer, chunking, upload /
reindex / deactivate / delete, upload validation, prompt-injection filtering,
settings validation and synthetic-source labelling.

The evaluation golden set adds scenario-level checks for the nine required demos
including citation resolution, trace stage persistence and no-fabrication
assertions.

---

## 10. Project structure

```text
D:\agenticAI_Team
├─ backend
│  ├─ app
│  │  ├─ api/                 # chat, traces, documents, escalations, settings, health, users
│  │  ├─ core/config.py       # env-driven settings
│  │  ├─ services/            # retrieval, BM25, embeddings, sufficiency, decision,
│  │  │                       # answer generation, citations, web search, ingestion,
│  │  │                       # redaction, safety, security, escalation, orchestrator, seed
│  │  ├─ db.py / models.py / schemas.py / main.py
│  ├─ demo_docs/              # 10 synthetic policies
│  ├─ tests/                  # pytest suite (22 tests)
│  ├─ eval/run_eval.py        # golden-set evaluation (9 scenarios / 46 checks)
│  ├─ data/                   # SQLite DB and uploads (gitignored)
│  └─ requirements.txt
├─ frontend
│  ├─ src
│  │  ├─ components/          # Layout, TraceDrawer, citations, UI primitives, icons
│  │  ├─ pages/               # Chat, Documents, Traces, Escalations, Settings
│  │  ├─ api.ts / state.tsx / styles.css
│  │  └─ App.tsx / main.tsx
│  ├─ package.json / vite.config.ts / tsconfig.json
│  └─ dist/                   # production build served by FastAPI
├─ scripts/                   # setup, run-backend, run-frontend, run-demo, test
├─ .env.example
├─ ARCHITECTURE.md
└─ README.md
```

---

## 11. Security model and limitations

**Security model**

- Document authorization is applied *before* scoring or prompt construction.
  Unauthorized chunks cannot leak through citations or traces.
- Role is always resolved server-side from the demo user record; the client only
  supplies an opaque demo id.
- Trace access: employee → own; manager → own + same region/department; HR admin
  → all.
- Evidence passages flagged as prompt injection are excluded from retrieval and
  the warning is surfaced.
- PII redaction runs at ingestion and again on the final answer.
- Web fallback is allow-listed and disabled by default; an unavailable provider
  always produces an escalation, never a synthetic source.

**Known limitations (deliberate for a demo)**

- `X-Employee-Id` is **not authentication**. Production needs SSO/OIDC/JWT with
  signed claims and server-side session validation.
- All seeded policies are synthetic; the app is not legal or HR advice.
- The local embedder is lexical (signed word/character hashing), not semantic.
  Optional `sentence-transformers` improves recall but adds a large download.
- The sufficiency score is a transparent heuristic, not a calibrated probability;
  thresholds are tuned to this corpus.
- Contradiction detection targets same-region numeric claims anchored on the most
  distinctive question term. It is not general natural-language inference.
- PII redaction is regex-based and can miss unusual formats or over-redact.
- Scanned PDFs need OCR; the ingestion pipeline reports "no extractable text".
- SQLite and in-process retrieval are single-node; not sized for production.
- Questions are independent turns; there is no conversational memory.
- No streaming responses, document approval workflow, email delivery or real
  HRIS integration.

---

## 12. Troubleshooting

| Symptom | Fix |
| --- | --- |
| `Backend virtualenv not found` | Run `.\scripts\setup.ps1` |
| Port 8000 already in use | Stop the other process or run uvicorn with `--port 8001` and update the Vite proxy |
| `npm` not recognised | Install Node.js 18+ and reopen the terminal |
| Console garbles `₹` or `—` | `$env:PYTHONIOENCODING='utf-8'` before Python commands |
| UI shows “API unavailable” | Start the backend; check `http://127.0.0.1:8000/api/health` |
| Documents changed but answers are stale | Re-index the document, or delete the SQLite DB and restart |
| Answers are all “insufficient” | Check the active threshold in Settings; restore `0.40` |
| Web fallback always unavailable | Set `WEB_SEARCH_PROVIDER` and `WEB_SEARCH_API_KEY`, then restart |
| Upload rejected as scanned | Provide a text-based PDF or a DOCX/MD file |
"# HR-copilot"  
