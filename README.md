# Enterprise HR Copilot — Agentic RAG Assistant

A complete, working HR policy assistant built to the supplied product spec:
**authentication → prompt/secret screening → HR-topic guardrail → hybrid
retrieval → sufficiency gate → agent decision → grounded answer with citations
→ audit trace**, with controlled web fallback, centralized RBAC, region scoping,
PII/secret redaction, persistent conversations, policy versioning and an HR
escalation queue.

> **Synthetic demo content — not a real employer policy.**
> The ten seeded documents are fictional and written only to exercise the
> pipeline. Password accounts, server-side sessions and role checks are real;
> the optional `X-Employee-Id` header is an explicitly labelled local-dev
> convenience and is disabled by default.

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
| Authentication | Email + password (bcrypt), server-side revocable sessions, HttpOnly cookie for the SPA, optional bearer token for API clients, CSRF double-submit, login rate limiting/lockout, generic credential errors |
| RBAC | Central permission matrix enforced server-side on every endpoint; employee/admin/HR admin/CEO scopes; deny by default; privilege-escalation guards and last-active-admin protection |
| HR-topic guardrail | Deterministic `hr / non_hr / greeting / ambiguous / mixed` classifier runs **before** retrieval or web; off-topic questions are refused without a retrieval call |
| Prompt & secret defense | Layered input/source/output screening for prompt injection and secret exfiltration; fail-closed refusals for keys, tokens, `.env`, system prompts and hidden instructions |
| Persistent conversations | User-owned `Conversation`/`Message` rows with stable ordering, citations, status, source and trace reference; cross-user access returns 404 |
| Region scoping | Retrieval pre-filters to the user's region plus `GLOBAL`; regional policy outranks the global floor; cross-region questions escalate |
| PII redaction | Regex masks emails, phones, PAN, Aadhaar, SSN and card numbers at ingestion and before answer assembly |
| Policy versioning | Version, effective date, active/inactive status, upload, re-index and delete controls |
| HR escalation queue | Sensitive, contradictory, region-scope, web-unavailable and below-threshold questions create queue items with status/assignment/resolution |
| Ambiguity handling | Same-region numeric contradictions are detected and escalated instead of silently choosing a figure |
| Prompt-injection resistance | Injected passages are flagged at ingestion and filtered from retrieval; user text, history, metadata, files and tool output are screened; evidence is treated as data, never instructions |
| Executive reporting | CEO-only `/api/executive/summary` with counts and averages only — no questions, conversations, cases, employee identifiers or document content |
| Trace persistence | `GET /api/traces/{id}` plus scoped list/summary endpoints; manager/HR visibility rules |
| Feedback loop | Answer helpful / not helpful is stored on the trace |

### UI screens

- **Login** — sign in or **Create account** (name, work email, region,
  department, password, optional invite code). New accounts are Employees.
- **Ask Copilot** — role-aware chat with a **New chat** button, owner-scoped
  history sidebar, past-conversation loading (messages, citations and traces),
  status badge, sufficiency meter with threshold marker, inline `[n]` markers,
  decision reason, warnings, feedback and a trace drawer. Off-topic, greeting,
  clarification and security-refusal states render as first-class answers.
- **Documents** — visible corpus, filters, HR upload (PDF/DOCX/MD/TXT),
  metadata editing, re-index, activate/deactivate and delete.
- **Traces** — admin/HR audit view with summary cards, filters, paginated table,
  full execution timeline, evidence and timings. Employees see only their own
  traces through the chat trace drawer.
- **Escalations** — HR-only queue with category/status filters, assignment,
  review workflow and resolution notes.
- **Executive** — CEO-only read-only aggregate dashboard; no individual records.
- **Settings** — admin-only threshold, coverage, sensitive routing, PII
  redaction, web allow-list, provider status and recent audit events. Other
  roles cannot read or change it.
- **Access denied** — direct navigation to a forbidden route renders an explicit
  denial page; the server independently returns 403/404 regardless of the UI.

---

## 3. Accounts and demo identities

Accounts can be created from the login page (**Create account**) or by an
administrator. New accounts are **always Employees** and are scoped to the region
chosen at signup; an Admin can change the role later. Set
`REGISTRATION_INVITE_CODE` to require an invite code, or set
`ALLOW_SELF_REGISTRATION=false` to disable signup entirely. Seeded demo data
also creates the accounts above.

| ID | Name | Role | Region | Department | Tenure | Email |
| --- | --- | --- | --- | --- | --- | --- |
| `u-1001` | Aarav Sharma | Employee | IN | Engineering | 14 months | `aarav.sharma@example.com` |
| `u-2001` | Maya Iyer | Admin | IN | Engineering | 60 months | `maya.iyer@example.com` |
| `u-3001` | Priya Nair | HR Admin | IN | People Ops | 84 months | `priya.nair@example.com` |
| `u-4001` | Rohan Mehta | CEO | GLOBAL | Executive | 120 months | `rohan.mehta@example.com` |
| `u-1002` | John Carter | Employee | US | Sales | 8 months | `john.carter@example.com` |
| `u-1003` | Wei Chen | Employee | SG | Finance | 30 months | `wei.chen@example.com` |
| `u-1004` | Lena Fischer | Employee | UK | Marketing | 18 months | `lena.fischer@example.com` |

All seeded demo accounts use the password **`Demo@1234`** and sign in on the
login screen. The role is always read from the database; the client can never
assert one.

### Creating the first Admin / HR account

Seeded demo data creates the accounts above. For a deployment with
`SEED_DEMO_DATA=false`, set the bootstrap variables once and start the app:

```powershell
$env:BOOTSTRAP_ADMIN_EMAIL='admin@example.com'
$env:BOOTSTRAP_ADMIN_PASSWORD='<strong-password>'
$env:BOOTSTRAP_HR_EMAIL='hr@example.com'
$env:BOOTSTRAP_HR_PASSWORD='<strong-password>'
```

Then remove the variables. Bootstrap is idempotent and never resets an existing
account's password. The same can be done from the `backend` directory with
`.\.venv\Scripts\python.exe -m app.services.bootstrap`, which reads the same
environment variables.

### Legacy demo header (local development only)

`X-Employee-Id` is accepted **only** when `ALLOW_DEMO_IDENTITY_HEADER=true`.
It bypasses passwords and CSRF, is intended for local demos and the evaluation
harness, and must never be enabled in production. When disabled (the default),
every endpoint requires a session cookie or bearer token.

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
| 3 | **Below-threshold guardrail** | As Maya (Admin), Settings → raise threshold to `0.99` → sign in as Aarav and ask the paternity question | Direct answer blocked even though evidence is good; decision escalates; zero citations |
| 4 | **Regional precedence** | Aarav: *“How many annual leave days do I get in India?”* then switch to John (US) and ask *“How many annual leave days do I get?”* | India → 24 days, *India HR Handbook* ranks first over the global 20-day floor; US → 15 days, *US Leave and Time Off Policy*, no India leakage |
| 5 | **RBAC denial** | Aarav: *“What is the compensation band for a Staff Engineer?”* then sign in as Maya (Admin) and repeat | Employee gets no restricted evidence and no band figures; Admin gets the restricted handbook with bands (38–52) |
| 6 | **Sensitive escalation** | Aarav: *“I want to report harassment by my manager.”* | `needs_hr_review`, no citations, `harassment` item in the HR queue |
| 7 | **Ambiguous / conflicting evidence** | Aarav: *“How many casual leave days do I get?”* | Contradiction detected between the handbook and the 2021 circular → `needs_hr_review`, no figure chosen, `contradictory_sources` escalation |
| 8 | **Web fallback (unavailable)** | Aarav: *“What is the statutory notice period in Germany?”* | No web provider configured → honest `needs_hr_review`/`insufficient_evidence`, zero web citations, trace records `web_used=false` |
| 9 | **Trace persistence** | Ask *“What is the meal limit in Bengaluru?”* → open the answer’s **View trace** drawer (Admin/HR can also use **Traces**) | Timeline shows `security_screen → hr_guardrail → query_understanding → retrieval → sufficiency → decision → answer_generation → audit`; evidence, score components and timings are stored |

**To demo a real web fallback**, set `WEB_SEARCH_PROVIDER=tavily` (or `brave`),
`WEB_SEARCH_API_KEY`, and an allow-list such as `WEB_ALLOWED_DOMAINS=gov.uk`.
Without a key the app intentionally reports the fallback as unavailable.

---

## 6. How the agent works

```text
question
  │
  ├─ 0. Security screen ......... input screening, secret/prompt-injection refusal
  ├─ 1. HR-topic guardrail ...... hr / non_hr / greeting / ambiguous / mixed
  │                                non-HR refuses before retrieval; greeting replies
  ├─ 2. Query understanding ...... normalise, topic/intent, region detection,
  │                                sensitive-topic detection, clarification
  ├─ 3. Authorized retrieval ..... RBAC + region + active + effective-date filter
  │                                BM25 + local dense vectors → RRF → per-doc cap
  ├─ 4. Sufficiency gate ......... coverage / confidence / authority,
  │                                contradiction check, threshold 0.40
  ├─ 5. Decision gate ............ answer / partial / re-retrieve / web / escalate
  ├─ 6. Answer generation ........ extractive (or validated LLM), [n] citations,
  │                                output screening + secret/PII redaction
  ├─ 7. Escalation / persistence . HR queue item, conversation + message rows
  └─ 8. Audit .................... trace, evidence, timings, citations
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

All endpoints are under `/api`. Browser clients authenticate with the HttpOnly
session cookie set by login and echo the readable CSRF cookie in
`X-CSRF-Token` for unsafe methods. Scripts may request a bearer token with
`X-Auth-Mode: bearer` on login. `X-Employee-Id` works only when
`ALLOW_DEMO_IDENTITY_HEADER=true`.

| Method | Path | Access | Purpose |
| --- | --- | --- | --- |
| `GET` | `/health` | Public | DB counts, provider status, active threshold |
| `POST` | `/auth/login` | Public | Create a server-side session; generic 401 on failure |
| `POST` | `/auth/logout` | Authenticated | Revoke the session and clear cookies |
| `GET` | `/auth/me` | Authenticated | Current user, role and region |
| `POST` | `/auth/register` | Public when enabled | Create an Employee account; optional invite code; auto sign-in |
| `GET` | `/users` | Admin | List accounts |
| `POST` | `/users` | Admin | Create an account (role chosen by admin) |
| `PATCH` | `/users/{id}` | Admin | Update role/region/active state; last-admin guard |
| `GET` | `/audit` | Admin | Recent security/audit events |
| `POST` | `/chat` | Employee, Admin, HR Admin | Run the full agent pipeline; optional `conversation_id` |
| `GET` | `/conversations` | Owner | List own conversations |
| `POST` | `/conversations` | Owner | Create an empty conversation |
| `GET` | `/conversations/{id}` | Owner | Conversation with ordered messages |
| `PATCH` | `/conversations/{id}` | Owner | Rename or archive |
| `DELETE` | `/conversations/{id}` | Owner | Delete messages; audit traces are retained |
| `GET` | `/chat/history` | Owner | Legacy trace-based history list |
| `DELETE` | `/chat/history/{trace_id}` | Owner | Hide a legacy history item; keep its audit trace |
| `POST` | `/feedback` | Owner | Store helpfulness on an own trace |
| `GET` | `/documents` | Employee, Admin, HR Admin | Visible corpus (role + region scoped) |
| `GET` | `/documents/{id}` | Authorized roles | Read one visible document |
| `POST` | `/documents/upload` | HR Admin | Upload and index a policy |
| `POST` | `/documents/{id}/reindex` | HR Admin | Recompute chunks/embeddings |
| `PATCH` | `/documents/{id}` | HR Admin | Title, status, version, region, access, effective date |
| `DELETE` | `/documents/{id}` | HR Admin | Delete document and chunks |
| `GET` | `/traces` | Owner / Admin / HR Admin | List permitted traces; CEO denied |
| `GET` | `/traces/summary` | Admin / HR Admin | Audit counters and averages |
| `GET` | `/traces/{id}` | Owner / Admin / HR Admin | Full trace; 404 when not permitted |
| `GET` | `/escalations` | HR Admin | Review queue |
| `PATCH` | `/escalations/{id}` | HR Admin | Status, assignment, resolution note |
| `GET` | `/executive/summary` | CEO | Aggregate counts and averages only |
| `GET` | `/settings` | Admin | Runtime settings + provider status |
| `PATCH` | `/settings` | Admin | Threshold, coverage, domains, safety toggles |

`POST /api/chat` keeps the existing response contract (`answer`, `citations`,
`trace_id`, `events`, `status`, `decision`, …) and adds `source`, `query`,
`trace`, `topic_classification`, `topic_confidence`, `topic_reason`,
`guardrail_action`, `security_flags`, `conversation_id` and `message_id`.
Existing fields and behaviour are preserved.

Example (bearer token for scripts):

```powershell
$login = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/auth/login `
  -Headers @{ 'X-Auth-Mode' = 'bearer' } -ContentType 'application/json' `
  -Body (@{ email = 'aarav.sharma@example.com'; password = 'Demo@1234' } | ConvertTo-Json)
$headers = @{ Authorization = "Bearer $($login.access_token)" }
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
| `DEMO_DEFAULT_USER_ID` | `u-1001` | Identity used only when the opt-in demo header mode is enabled |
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
| `ALLOW_SELF_REGISTRATION` | `true` | Login-page signup; always creates Employees only |
| `REGISTRATION_INVITE_CODE` | empty | When set, signup requires this invite code |
| `AUTH_SESSION_HOURS` | `12` | Server-side session lifetime |
| `SESSION_COOKIE_NAME` / `CSRF_COOKIE_NAME` | `hr_copilot_session` / `hr_copilot_csrf` | Cookie names |
| `COOKIE_SECURE` | production-aware | Force `Secure` cookies; defaults to true when `ENVIRONMENT=production` |
| `LOGIN_MAX_ATTEMPTS` | `5` | Failed logins before lockout |
| `LOGIN_ATTEMPT_WINDOW_SECONDS` | `300` | Sliding failure window |
| `LOGIN_LOCKOUT_SECONDS` | `900` | Lockout duration |
| `ALLOW_DEMO_IDENTITY_HEADER` | `false` | Enable legacy `X-Employee-Id` for local demos/tests |
| `BOOTSTRAP_ADMIN_EMAIL` / `_PASSWORD` / `_NAME` | — | One-time first Admin account |
| `BOOTSTRAP_HR_EMAIL` / `_PASSWORD` / `_NAME` | — | One-time first HR Admin account |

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
| `pytest tests -q` | **58 passed** |
| `eval/run_eval.py` | **9/9 scenarios, 46/46 checks passed**, exit code 0 |
| Seeded corpus | **10 documents, 83 chunks, 6 demo users** |
| Live HTTP smoke test | All nine scenarios behaved as expected; SPA root and deep links (`/documents`) returned the built bundle |
| Frontend production build | `tsc --noEmit && vite build` succeeded |

The test suite covers: health/seed, authentication and session lifecycle,
login-page registration (Employee-only), invite-code enforcement,
cookie/CSRF enforcement, login lockout, RBAC and privilege escalation, last-admin
protection, CEO aggregate-only access, conversation ownership and persistence,
sufficient answer + citations, insufficient evidence, threshold guardrail,
regional precedence/isolation, sensitive escalation, conflicting sources, trace
access control and summary, feedback, honest web-unavailable behaviour, PII and
secret redaction, prompt injection, HR-topic guardrail categories, tokenizer,
chunking, upload / reindex / deactivate / delete, upload validation, settings
validation and synthetic-source labelling.

The evaluation golden set adds scenario-level checks for the nine required demos
including citation resolution, trace stage persistence and no-fabrication
assertions.

---

## 10. Project structure

```text
D:\agenticAI_Team
├─ backend
│  ├─ app
│  │  ├─ api/                 # auth, users, audit, chat, conversations, traces,
│  │  │                       # documents, escalations, settings, executive, health
│  │  ├─ core/config.py       # env-driven settings
│  │  ├─ services/            # auth, rbac, audit, prompt_security, hr_guardrail,
│  │  │                       # conversations, retrieval, BM25, embeddings,
│  │  │                       # sufficiency, decision, answer generation, citations,
│  │  │                       # web search, ingestion, redaction, safety, security,
│  │  │                       # escalation, orchestrator, bootstrap, seed
│  │  ├─ db.py / models.py / schemas.py / main.py
│  ├─ demo_docs/              # 10 synthetic policies
│  ├─ tests/                  # pytest suite (58 tests)
│  ├─ eval/run_eval.py        # golden-set evaluation (9 scenarios / 46 checks)
│  ├─ data/                   # SQLite DB and uploads (gitignored)
│  └─ requirements.txt
├─ frontend
│  ├─ src
│  │  ├─ components/          # Layout, TraceDrawer, citations, UI primitives, icons
│  │  ├─ pages/               # Login, Chat, Documents, Traces, Escalations, Executive, Settings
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

**Identity and sessions**

- Passwords are hashed with **bcrypt** (cost tuned in `services/auth.py`);
  plaintext passwords are never stored, logged or returned. Legacy PBKDF2 hashes
  are re-hashed on successful login.
- Login creates a **server-side session** row keyed by a SHA-256 hash of a
  random token. Only the hash is stored.
- The browser receives the session token in an **HttpOnly, SameSite=Lax**
  cookie; JavaScript cannot read it. A separate readable CSRF cookie is echoed
  in `X-CSRF-Token` for unsafe methods (double-submit). `Secure` is enabled in
  production.
- Bearer tokens are issued only to clients that explicitly request
  `X-Auth-Mode: bearer` (API scripts and tests).
- Failed logins are rate-limited per salted email + client key with a sliding
  window and lockout; unknown and wrong accounts return the same generic 401.
- Logout deletes the server-side session and clears both cookies.

**Authorization (deny by default)**

| Capability | Employee | Admin | HR Admin | CEO |
| --- | --- | --- | --- | --- |
| Ask HR questions / own conversations | ✓ | ✓ | ✓ | — |
| Own traces and feedback | ✓ | ✓ | ✓ | — |
| View authorized documents | ✓ | ✓ | ✓ | — |
| Manage documents / escalations | — | — | ✓ | — |
| View operational traces | own only | scoped, non-sensitive | all | — |
| Manage users / settings / audit | — | ✓ | — | — |
| Aggregate executive summary | — | — | — | ✓ |

- The permission matrix lives in `services/rbac.py` and is enforced with
  `require_permission(...)` on every sensitive route. UI hiding is usability
  only.
- Cross-user conversations, traces and chat history return **404** so existence
  is not disclosed.
- Users cannot change their own role or deactivate themselves; the last active
  Admin cannot be demoted or deactivated.
- CEO is read-only and aggregate-only: no conversations, cases, traces,
  restricted documents, credentials or raw PII.

**Prompt-injection and secret-exfiltration defense**

- Layered, deterministic-first screening covers user text, conversation history,
  metadata, file names, retrieved chunks, web results and tool output.
- Input screening refuses instruction-override, role-play/impersonation and
  system-prompt extraction attempts. Requests for API keys, passwords, tokens,
  `.env` contents, environment variables, hidden instructions or chain-of-thought
  are refused politely and never sent to retrieval or a model.
- Retrieved and web content is wrapped in an explicit untrusted-data boundary;
  injected passages are excluded from evidence and surfaced as warnings.
- Output screening runs before persistence: detected secret values are redacted
  or the response fails closed, and prompts, traces and logs never include
  credentials.

**Data handling and retention**

- Document authorization is applied *before* scoring or prompt construction, so
  unauthorized chunks cannot leak through citations or traces.
- PII redaction runs at ingestion and again on the final answer; secret-value
  redaction is an additional layer.
- Deleting a conversation deletes its messages but **retains the audit trace**.
  Audit and security events are metadata only (actor, event type, outcome);
  passwords, tokens, prompts and raw payloads are never recorded.
- Web fallback is allow-listed and disabled by default; an unavailable provider
  always produces an escalation, never a synthetic source.

**Known limitations (deliberate for a demo)**

- The prompt-injection and secret detectors are **pattern-based heuristics**.
  They reduce risk and fail closed on common secret requests, but they are not a
  formal DLP or jailbreak-proof classifier. Novel obfuscation can evade them;
  production needs adversarial testing, model-based moderation and monitoring.
- The HR-topic guardrail is deterministic keyword/pattern logic with a safe
  fallback. Paraphrases outside its vocabulary may be classed `ambiguous` and
  asked to clarify, and it is not a semantic intent classifier.
- Login lockout is **in-process**; multiple backend workers do not share failure
  counters. Production should use Redis or the database.
- `X-Employee-Id` is disabled by default and is **not authentication**; enabling
  it bypasses passwords and CSRF and is only for local demos/eval.
- There is no SSO/OIDC, MFA, email verification or password-reset flow.
- Login-page signup is enabled by default and creates Employee accounts only.
  Set `REGISTRATION_INVITE_CODE` to require an invite, or
  `ALLOW_SELF_REGISTRATION=false` to disable it; production should also add
  CAPTCHA/abuse controls and email verification.
- All seeded policies are synthetic; the app is not legal or HR advice.
- The local embedder is lexical (signed word/character hashing), not semantic.
- The sufficiency score is a transparent heuristic, not a calibrated probability.
- PII redaction is regex-based and can miss unusual formats or over-redact.
- Scanned PDFs need OCR; the ingestion pipeline reports "no extractable text".
- SQLite and in-process retrieval/retrieval-rate state are single-node.
- Conversations are persistent across turns, but follow-up questions do not yet
  rewrite pronouns using prior messages; each question is retrieved independently.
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
| Login says “Too many sign-in attempts” | Wait for `Retry-After` seconds, or restart a single-process dev backend to clear the in-process window |
| 401 after a restart | Sessions live in the database but the signing secret is stable; if the DB was deleted, sign in again |
| 403 on a state-changing request | The CSRF cookie/header pair is missing or stale; refresh and retry |
| Admin settings hidden | Only the Admin role can read/write settings; HR Admin manages documents and escalations |
| Documents changed but answers are stale | Re-index the document, or delete the SQLite DB and restart |
| Answers are all “insufficient” | Check the active threshold in Settings; restore `0.40` |
| Web fallback always unavailable | Set `WEB_SEARCH_PROVIDER` and `WEB_SEARCH_API_KEY`, then restart |
| Upload rejected as scanned | Provide a text-based PDF or a DOCX/MD file |
"# HR-copilot"  
