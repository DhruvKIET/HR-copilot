from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import date

import numpy as np
from sqlalchemy import and_, or_, select, true
from sqlalchemy.orm import Session

from ..models import Chunk, Document, User
from .bm25 import BM25Index
from .embeddings import get_embedder
from .query_understanding import LOCATION_TOKENS, QUERY_FILLER
from .safety import looks_like_injection
from .text_utils import content_tokens, match_key, match_keys, tokenize, LOW_SIGNAL

ROLE_ORDER = {"employee": 0, "admin": 1, "hr_admin": 2, "ceo": 3}
RRF_K = 60
MAX_CHUNKS_PER_DOCUMENT = 3


@dataclass
class Evidence:
    chunk_id: str
    document_id: str
    title: str
    section: str | None
    page: int | None
    version: str
    effective_date: str | None
    region: str
    access_role: str
    doc_type: str
    is_synthetic: bool
    text: str
    bm25_score: float = 0.0
    vector_score: float = 0.0
    rrf_score: float = 0.0
    rank: int = 0
    term_coverage: float = 0.0
    injection_flag: bool = False

    def snippet(self, limit: int = 300) -> str:
        text = " ".join(self.text.split())
        return text if len(text) <= limit else text[: limit - 1].rsplit(" ", 1)[0] + "…"


@dataclass
class RetrievalOutcome:
    evidence: list[Evidence] = field(default_factory=list)
    candidate_count: int = 0
    used_documents: int = 0
    methods: list[str] = field(default_factory=list)
    term_weights: dict[str, float] = field(default_factory=dict)
    query_keys: set[str] = field(default_factory=set)
    filtered_injection: int = 0
    timings: dict[str, int] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


def allowed_roles(role: str) -> list[str]:
    level = ROLE_ORDER.get(role, 0)
    return [name for name, rank in ROLE_ORDER.items() if rank <= level]


def accessible_documents_clause(user: User, policy_region: str | None = None):
    """RBAC + region scope, applied *before* any evidence reaches the LLM.

    CEO is the only global role: it can retrieve across every configured region.
    Every other role is restricted to its own region plus the global floor.
    """
    roles = allowed_roles(user.role)
    region = policy_region or user.region
    region_clause = (
        true()
        if user.role == "ceo"
        else or_(Document.region == region, Document.region == "GLOBAL")
    )
    return and_(
        Document.status == "active",
        Document.access_role.in_(roles),
        region_clause,
        or_(Document.effective_date.is_(None), Document.effective_date <= date.today()),
    )


def _load_authorized_rows(db: Session, user: User, policy_region: str | None = None) -> list[tuple[Chunk, Document]]:
    stmt = (
        select(Chunk, Document)
        .join(Document, Chunk.document_id == Document.id)
        .where(accessible_documents_clause(user, policy_region))
    )
    return list(db.execute(stmt).all())


def _term_coverage(text_keys: set[str], query_weights: dict[str, float]) -> float:
    total = sum(query_weights.values())
    if total <= 0:
        return 0.0
    found = sum(weight for key, weight in query_weights.items() if key in text_keys)
    return found / total


def retrieve(
    db: Session,
    user: User,
    query: str,
    top_k: int = 7,
    exclude_chunk_ids: set[str] | None = None,
    policy_region: str | None = None,
) -> RetrievalOutcome:
    """Hybrid retrieval: BM25 + dense vectors, fused with Reciprocal Rank Fusion."""
    timings: dict[str, int] = {}
    exclude_chunk_ids = exclude_chunk_ids or set()
    region = policy_region or user.region

    t0 = time.perf_counter()
    rows = _load_authorized_rows(db, user, region)
    filtered_injection = 0
    usable: list[tuple[Chunk, Document]] = []
    for chunk, document in rows:
        if chunk.id in exclude_chunk_ids:
            continue
        if chunk.injection_flag or looks_like_injection(chunk.text):
            filtered_injection += 1
            continue
        usable.append((chunk, document))
    timings["load_and_filter_ms"] = int((time.perf_counter() - t0) * 1000)

    query_tokens = [
        token
        for token in content_tokens(query)
        if token not in QUERY_FILLER and token not in LOCATION_TOKENS and "'" not in token
    ]
    if not query_tokens or not usable:
        return RetrievalOutcome(
            candidate_count=len(usable),
            filtered_injection=filtered_injection,
            timings=timings,
            notes=["No indexed evidence available for this role/region."],
        )

    t0 = time.perf_counter()
    bm25 = BM25Index([(chunk.id, chunk.text) for chunk, _ in usable])
    bm25_scores = bm25.score(query_tokens)
    timings["bm25_ms"] = int((time.perf_counter() - t0) * 1000)

    t0 = time.perf_counter()
    embedder = get_embedder()
    try:
        matrix = np.vstack(
            [np.frombuffer(chunk.embedding, dtype=np.float32) for chunk, _ in usable]
        )
    except ValueError:
        matrix = np.zeros((0, embedder.dim), dtype=np.float32)
    query_vector = embedder.embed_query(query)
    if matrix.shape[0] and matrix.shape[1] == query_vector.shape[0]:
        vector_scores_array = matrix @ query_vector
    else:
        vector_scores_array = np.zeros(len(usable), dtype=np.float32)
    vector_scores = {
        usable[i][0].id: float(vector_scores_array[i]) for i in range(len(usable))
    }
    timings["vector_ms"] = int((time.perf_counter() - t0) * 1000)

    bm25_ranked = sorted(bm25_scores, key=bm25_scores.get, reverse=True)
    vector_ranked = sorted(
        (cid for cid in vector_scores if vector_scores[cid] > 0),
        key=vector_scores.get,
        reverse=True,
    )
    bm25_rank = {cid: rank for rank, cid in enumerate(bm25_ranked, start=1)}
    vector_rank = {cid: rank for rank, cid in enumerate(vector_ranked, start=1)}

    by_id = {chunk.id: (chunk, document) for chunk, document in usable}

    # IDF weights for transparent coverage scoring, using only authorized docs.
    # Coverage is measured on *distinctive* terms: words that appear in most
    # chunks ("leave", "days", "policy") say little about which policy answers
    # the question, so a single rare anchor ("paternity", "hotel") drives it.
    n_candidates = len(usable)
    max_df = max(2, int(0.12 * n_candidates))
    distinctive = [
        token
        for token in query_tokens
        if bm25.doc_freq.get(token, 0) <= max_df
        and token not in LOW_SIGNAL
        and match_key(token) not in LOW_SIGNAL
    ]
    scoring_tokens = distinctive or query_tokens

    query_weights: dict[str, float] = {}
    for token in scoring_tokens:
        key = match_key(token)
        weight = min(max(bm25.idf_weight(token), 0.15), 3.0)
        query_weights[key] = max(query_weights.get(key, 0.0), weight)
    total_weight = sum(query_weights.values()) or 1.0
    query_keys = set(query_weights)

    scored: list[Evidence] = []
    for chunk_id in sorted(set(bm25_rank) | set(vector_rank)):
        chunk, document = by_id[chunk_id]
        rrf = 0.0
        if chunk_id in bm25_rank:
            rrf += 1.0 / (RRF_K + bm25_rank[chunk_id])
        if chunk_id in vector_rank:
            rrf += 1.0 / (RRF_K + vector_rank[chunk_id])

        text_keys = match_keys(tokenize(chunk.text))
        coverage = _term_coverage(text_keys, query_weights)

        # Regional policies outrank the global framework for regional questions.
        applicability = 1.18 if document.region == region else 1.0
        fused = rrf * applicability + 0.02 * coverage

        scored.append(
            Evidence(
                chunk_id=chunk.id,
                document_id=document.id,
                title=document.title,
                section=chunk.section,
                page=chunk.page,
                version=document.version,
                effective_date=document.effective_date.isoformat()
                if document.effective_date
                else None,
                region=document.region,
                access_role=document.access_role,
                doc_type=document.doc_type,
                is_synthetic=document.is_synthetic,
                text=chunk.text,
                bm25_score=round(bm25_scores.get(chunk_id, 0.0), 4),
                vector_score=round(vector_scores.get(chunk_id, 0.0), 4),
                rrf_score=round(fused, 6),
                term_coverage=round(coverage, 4),
                injection_flag=chunk.injection_flag,
            )
        )

    scored.sort(key=lambda e: e.rrf_score, reverse=True)

    # Drop passages that are substantively unrelated to the question so that
    # noisy vector neighbours do not dilute confidence or clutter citations.
    best_coverage = max((e.term_coverage for e in scored), default=0.0)
    if best_coverage > 0:
        scored = [e for e in scored if e.term_coverage >= 0.25 * best_coverage]

    selected: list[Evidence] = []
    per_document: dict[str, int] = {}
    for evidence in scored:
        if per_document.get(evidence.document_id, 0) >= MAX_CHUNKS_PER_DOCUMENT:
            continue
        selected.append(evidence)
        per_document[evidence.document_id] = per_document.get(evidence.document_id, 0) + 1
        if len(selected) >= top_k:
            break

    for rank, evidence in enumerate(selected, start=1):
        evidence.rank = rank

    return RetrievalOutcome(
        evidence=selected,
        candidate_count=len(usable),
        used_documents=len({e.document_id for e in selected}),
        methods=["bm25", "dense-vector", "rrf-fusion"],
        term_weights={k: v / total_weight for k, v in query_weights.items()},
        query_keys=query_keys,
        filtered_injection=filtered_injection,
        timings=timings,
        notes=[],
    )
