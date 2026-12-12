# Architecture — Enterprise HR Copilot

This document describes how the agent actually works, the guarantees it enforces,
and the deliberate trade-offs of the demo.

---

## 1. System view

```text
┌──────────────────────────────┐        ┌──────────────────────────────────────┐
│ React + TypeScript + Vite    │  HTTP  │ FastAPI                              │
│                              │ /api   │                                      │
│ Ask Copilot                  │◄──────►│ /chat   /traces   /documents         │
│ Documents                    │        │ /escalations   /settings   /health   │
│ Traces + trace drawer        │        │                                      │
│ Escalations                  │        │ Auth shim: X-Employee-Id → DB user   │
│ Settings                     │        │ Role / region resolved server-side   │
└──────────────────────────────┘        └───────────────┬──────────────────────┘
                                                        │
                                            ┌───────────▼────────────┐
                                            │ Agent orchestrator     │
                                            │ (one transaction/ask)  │
                                            └───────────┬────────────┘
                                                        │
        ┌───────────────────────────────────────────────┼───────────────────────────────────────────────┐
        │                                               │                                               │
┌───────▼────────┐                            ┌─────────▼─────────┐                            ┌────────▼────────┐
│ Query          │                            │ Hybrid retrieval  │                            │ Answer + audit  │
│ understanding  │                            │ BM25 + dense +RRF │                            │ citations/trace │
└───────┬────────┘                            └─────────┬─────────┘                            └────────┬────────┘
        │                                               │                                               │
        │                                     ┌─────────▼─────────┐                                     │
        │                                     │ Sufficiency gate  │                                     │
        │                                     │ coverage/conf/auth│                                     │
        │                                     └─────────┬─────────┘                                     │
        │                                               │                                               │
        │                                     ┌─────────▼─────────┐                                     │
        └────────────────────────────────────►│ Decision gate     │─────────────────────────────────────┘
                                              │ answer/partial/   │
                                              │ re-retrieve/web/  │
                                              │ escalate/clarify  │
                                              └─────────┬─────────┘
                                                        │
                                    ┌───────────────────▼───────────────────┐
                                    │ SQLite: users, documents, chunks,     │
                                    │ traces, escalations, runtime settings │
                                    └───────────────────────────────────────┘
```

The frontend is a static SPA. In production FastAPI serves `frontend/dist` and
falls back to `index.html` for client-side routes. In development Vite proxies
`/api` to port 8000.

---

## 2. Request lifecycle

`POST /api/chat` calls `services/orchestrator.answer_question`, which executes
seven traced stages inside one request.

### Stage 1 — Query understanding

`query_understanding.analyze(question, user)` produces:

- normalized text (whitespace, punctuation, casing)
- topic (`leave`, `benefits`, `expenses`, `conduct`, `performance`, `it_security`,
  `payroll`, `onboarding`, `general`)
- intent (`information`, `entitlement`, `reporting`, `policy_lookup`, …)
- detected region from explicit country/city mentions
- `region_mismatch` when the question names another region
- sensitive category (`harassment`, `medical`, `legal`, `termination`, disputes)
- clarification need for critically underspecified questions
- an expanded query (topic synonyms) used only for the web provider

**Important:** the user's authorized region comes from the database, not from
free text. Region detection is used to *escalate* cross-region questions, not to
widen access.

### Stage 2 — Authorized hybrid retrieval

`hybrid_search.retrieve` is the only path to evidence. Before any scoring:

1. Load all chunks the user may access:
   - `document.status == "active"`
   - `document.access_role IN allowed_roles(user.role)`
   - `document.region IN (user.region, "GLOBAL")`
   - `effective_date IS NULL OR effective_date <= today`
2. Drop excluded chunk ids (used by tests/re-retrieval).
3. Drop chunks flagged as prompt injection, either at ingestion or by a runtime
   pattern check.
4. Tokenize the question; remove question filler (`many`, `based`, `would`,
   contractions) and location tokens (handled by region scoping).
5. Compute **BM25** scores over the authorized corpus.
6. Embed the query with the configured embedder and rank by cosine similarity.
7. Fuse the two rankings with **Reciprocal Rank Fusion**:
   `rrf = 1/(60 + bm25_rank) + 1/(60 + vector_rank)`.
8. Score each candidate’s **term coverage** against IDF-weighted, distinctive
   question tokens. Very common corpus terms are removed (`max_df = 12%` of
   candidates) so “leave” does not drown out “paternity”.
9. Prefer the user’s regional document (`×1.18` applicability), add a small
   coverage bonus, sort, and discard candidates below 25% of the best coverage.
10. Select at most **7** passages with at most **3 chunks per document**.

The returned object contains evidence, term weights, methods, candidate counts,
the filtered-injection count and timing.

### Stage 3 — Sufficiency gate

`sufficiency.evaluate` is intentionally transparent. It is a weighted checklist,
not a trained classifier.

```text
top3_union_coverage = Σ weights of question keys found in the top 3 passages
best_coverage       = max single-passage term coverage
coverage            = 0.60·top3_union_coverage + 0.40·best_coverage

agreement           = share of weight found in ≥2 top-5 passages
confidence          = 0.65·best_coverage + 0.35·agreement

authority           = weighted(region applicability, effective-date freshness)
                      over the top 3 passages (global = 0.85× regional)

base                = 0.50·coverage + 0.30·confidence + 0.20·authority
score               = clamp(base·(0.60 + 0.40·coverage) − contradiction_penalty)
```

Labels: `HIGH ≥ 0.70`, `MEDIUM ≥ 0.50`, `LOW < 0.50`.

The result records coverage, confidence, authority, the penalty, missing terms,
evidence ids, the exact threshold and a human-readable explanation. All of it is
stored on the trace.

**Region-aware authority / freshness:** a regional document is worth more than
the global floor; older documents lose authority gradually (1.0 up to 12 months,
declining to 0.5 after 60 months).

### Stage 4 — Decision gate

`decision.decide` applies rules in this order:

| Condition | Action | Status |
| --- | --- | --- |
| Needs clarification | `clarify` | `clarification_needed` |
| Sensitive topic | `escalate` | `needs_hr_review` |
| Region mismatch vs. user scope | `escalate` | `needs_hr_review` |
| Contradiction detected | `escalate` | `needs_hr_review` |
| Below threshold or below coverage floor | `web_fallback` if configured and suitable, else `escalate` | `answered_web` / `insufficient_evidence` |
| High coverage + high confidence | `answer_internal` | `answered_internal` |
| Partial coverage + high confidence | `answer_partial` | `answered_partial` (+ policy-gap escalation) |
| High coverage + low confidence, first attempt | `re_retrieve` | `re_retrieval` |
| Still ambiguous after re-retrieval | `escalate` | `needs_hr_review` |
| Everything else | `escalate` | `insufficient_evidence` |

A **hard guardrail** is applied after the decision: if an answer action survives
but the score is below the runtime threshold or coverage is below
`min_coverage_for_answer`, it is converted to an escalation. This means changing
the threshold cannot accidentally let a weak answer through.

Sensitive questions and contradictions are checked **before** the threshold, so
good retrieval cannot override a mandatory human review.

### Stage 5 — Controlled web fallback

Web search is attempted only when:

- internal evidence is below the guardrail (or coverage and confidence are both
  low), **and**
- a provider is configured (`tavily` or `brave` with a key), **and**
- the question is not explicitly internal (`my balance`, `our policy`, …), **and**
- the topic is suitable (leave, benefits, onboarding, expenses, general), **and**
- the domain allow-list (runtime setting) is respected.

If the provider is absent or returns nothing, the orchestrator **does not create
a source**. It escalates with `web_unavailable` and records
`web_used=false`, `web_status`. This is the default demo behaviour.

### Stage 6 — Answer generation and citations

- **Demo mode (default):** a deterministic extractive writer selects verbatim
  sentences from focused, high-coverage passages, anchors on question terms,
  prefers regional text and quantity-bearing sentences, deduplicates sentences,
  and appends `[n]` markers. This guarantees every claim exists in the corpus.
- **LLM mode (`openai` / `ollama`):** the model receives numbered evidence and a
  strict system prompt. The returned citation ids are validated against the
  supplied evidence. Unknown ids are dropped; if validation fails or the model
  errors, the pipeline falls back to the extractive writer.
- **Web-assisted:** web results are cited with URL/domain/retrieval timestamp;
  the answer is labelled `answered_web`.
- The final answer is PII-redacted once more as a last line of defence.

### Stage 7 — Escalation and audit

If the decision requires escalation, an `Escalation` row is created with a
category (`harassment`, `medical`, `legal`, `termination`, `contradictory_sources`,
`region_scope`, `insufficient_evidence`, `web_unavailable`, `policy_gap`,
`ambiguous_evidence`). The trace stores the escalation id.

The `Trace` row contains:

- actor (id, role, region, department)
- question, normalized query, topic, intent, detected region
- status, decision, decision reason
- score components and threshold used
- answer, internal citations, web citations
- evidence summaries (scores, coverage, snippet)
- event timeline, timings, web status, re-retrieval flag, latency
- optional feedback

Nothing is written if the pipeline raises; the error path still records a trace
where possible and returns a safe error.

---

## 3. Retrieval design details

### Why BM25 + vectors?

BM25 is strong on exact HR vocabulary (“paternity”, “gratuity”, “per diem”) and
needs no model download. Dense vectors add tolerance for paraphrase. RRF avoids
having to calibrate incomparable score scales.

### Why a local hash embedder?

The demo must run offline without downloading PyTorch or a model. `LocalHashEmbedder`
uses BLAKE2b to hash word unigrams, word bigrams (#15) and character 4-grams
(#5) into a signed 1024-dimensional vector, then L2-normalises. It captures
lexical overlap and some morphology, not deep semantics. `sentence-transformers`
and OpenAI embeddings are supported behind `EMBEDDING_PROVIDER`.

### Scoring tokens

- Tokens are lowercased and stripped of punctuation.
- `QUERY_FILLER` removes words with no retrieval signal.
- `LOCATION_TOKENS` removes cities/countries because region filtering already
  handles them; leaving them in unfairly penalised valid regional answers.
- Low-signal corpus terms (`policy`, `days`, `limit`, `allowed`, …) are dropped
  when selecting distinctive tokens.
- IDF is capped at 3.0 and floored at 0.15 so one absent rare word cannot
  dominate, while common words cannot masquerade as evidence.

### Ranking and caps

- RRF `k = 60`.
- Regional documents get a 1.18 multiplier.
- A small coverage bonus (0.02) breaks ties.
- At most 3 chunks per document, at most `top_k` (7) passages.
- Candidates below 25% of the best coverage are discarded to keep citations
  relevant and confidence honest.

### Contradiction detection

Only for count/limit questions. The most distinctive query term (e.g. “casual”)
anchors the check. For each same-region document, numeric values in sentences
containing the anchor are collected. If two documents in the same region claim
different values (e.g. 8 vs 10 casual-leave days), the gate returns
`contradiction=True`, applies a 0.20 penalty and forces escalation. Values above
60 are ignored to avoid years and money.

The demo corpus deliberately includes `india_legacy_leave_circular_2021.md` to
exercise this path.

---

## 4. Data model

```text
User(id, name, role, region, department, tenure_months)
Document(id, title, filename, stored_path, doc_type, region, access_role,
         version, effective_date, status, is_synthetic, source_note,
         size_bytes, chunk_count, embedding_model, error, timestamps)
Chunk(id, document_id → Document, chunk_index, section, page, text,
      embedding BLOB, token_count, injection_flag)
Trace(id, created_at, user_id, user_role, user_region, department,
      question, normalized_query, topic, intent, detected_region,
      status, decision, decision_reason,
      sufficiency_score, coverage, confidence, authority,
      contradiction_penalty, threshold_used,
      answer, citations JSON, web_citations JSON, evidence JSON,
      events JSON, timings JSON, web_used, web_status, re_retrieval,
      escalation_id, latency_ms, feedback_helpful, feedback_comment)
Escalation(id, trace_id, user_id, question, reason, category, status,
           resolution_note, assigned_to, timestamps)
Setting(key, value JSON, updated_at)
```

Vectors are stored as raw float32 bytes and loaded into an in-memory NumPy
matrix per request. This is appropriate for the demo corpus; a production system
would use a real vector index.

---

## 5. Ingestion pipeline

```text
upload / seed
  → save to backend/data/uploads (or demo_docs)
  → parse by type:
       MD/Markdown → heading-aware blocks
       TXT        → numbered-heading-aware paragraphs
       PDF        → pypdf page text (no OCR)
       DOCX       → python-docx paragraphs
  → PII redaction (if enabled)
  → prompt-injection flagging
  → chunking: ≈780 chars, 140-char overlap, section/page metadata preserved
  → local hash embeddings (or configured provider)
  → Document + Chunk rows
```

Unsupported extensions, oversized files, unreadable/scanned PDFs and empty
documents raise a safe `IngestionError` that is shown to the HR admin. Deleting
a document cascades to its chunks. Re-indexing replaces chunks and recomputes
embeddings.

---

## 6. Security and access control

### Identity

The demo client sends `X-Employee-Id`. The server:

1. Looks up the user row.
2. Rejects unknown ids with `401`.
3. Uses the stored role/region for every decision.

No endpoint accepts a client-supplied role. `require_roles("hr_admin")` guards
uploads, document mutation, escalation management and settings writes.

### Document scope

`allowed_roles(role)` implements cumulative access:

- employee → `employee` documents
- manager → `employee` + `manager`
- HR admin → all roles

Region scope is `user.region` plus `GLOBAL`. HR admins are also region-scoped in
chat; they do not automatically retrieve other regions’ policies.

### Trace scope

- employee → own traces
- manager → own + same region and department
- HR admin → all traces

`GET /api/traces/{id}` returns `403` for other users. Document listings use the
same scope as retrieval, so an employee never sees a restricted document card.

### Prompt injection

At ingestion, text matching instruction-override patterns is flagged. At
retrieval, flagged chunks and runtime-detected injections are removed before
scoring and the response includes a warning. The LLM system prompt also states
that evidence is untrusted data. In demo mode the extractive writer cannot
execute instructions.

### PII

Regexes cover email, phone (separator-aware so policy numbers are not redacted),
PAN, Aadhaar, SSN and card numbers. Redaction happens at ingestion and again on
the final answer. This is a heuristic, not a DLP product.

---

## 7. Runtime settings

Stored in the `settings` table and exposed through `/api/settings`:

- `sufficiency_threshold` (default 0.40)
- `min_coverage_for_answer` (default 0.35)
- `web_allowed_domains`
- `sensitive_escalation_enabled`
- `pii_redaction_enabled`

HR changes apply to the next question. The trace records the threshold actually
used, so historical decisions remain auditable after a settings change.

Environment settings (`.env`) control providers, database, seeding, upload limits
and defaults. `.env.example` documents every variable.

---

## 8. Extension points

| Need | Change |
| --- | --- |
| Real authentication | Replace `services/security.get_current_user` with OIDC/JWT validation; keep the `User` contract |
| Better semantic retrieval | `EMBEDDING_PROVIDER=sentence-transformers`, re-index, keep RRF |
| Managed vector DB | Replace the SQLite vector matrix in `hybrid_search` with an adapter that returns ranked ids |
| Better answers | `LLM_PROVIDER=openai` or `ollama`; citation validation stays in place |
| Real web fallback | Add a provider adapter in `web_search.py`; enforce the same allow-list and no-fabrication contract |
| Production DB | Set `DATABASE_URL` and add migrations (Alembic) instead of `create_all` |
| More policy sources | Upload via HR console or extend `seed.DEMO_DOCUMENTS` |
| Evaluation | Add cases to `eval/run_eval.py` and golden expectations |

---

## 9. Design trade-offs

1. **Reproducibility over maximum accuracy.** Local hashing runs anywhere with no
   model download; a real embedding model is one env var away but changes scores
   and requires re-indexing.
2. **Extractive demo writer over an unvalidated LLM.** The demo cannot hallucinate
   a policy figure because every sentence is copied from evidence. LLM output is
   optional and citation-validated.
3. **Transparent heuristic over a black-box classifier.** Coverage is explainable
   to an auditor, at the cost of calibration.
4. **Honest failure over filler.** When evidence is weak or a provider is absent,
   the system escalates and says so. It never invents a web result or citation.
5. **Server-side scope over prompt instructions.** Authorization is applied to
   rows before retrieval; the model never sees what the user may not access.
