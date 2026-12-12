"""A small BM25 implementation.

Implemented in-house (about 50 lines) to keep the demo dependency-light and
fully deterministic. The formula is the standard Okapi BM25:

    score(q, d) = Σ_t idf(t) * (tf * (k1 + 1)) / (tf + k1 * (1 - b + b * |d| / avgdl))
    idf(t) = ln(1 + (N - df(t) + 0.5) / (df(t) + 0.5))
"""

from __future__ import annotations

import math
from collections import Counter

from .text_utils import tokenize


class BM25Index:
    def __init__(self, documents: list[tuple[str, str]], k1: float = 1.5, b: float = 0.75) -> None:
        self.k1 = k1
        self.b = b
        self.doc_ids: list[str] = []
        self.term_freqs: dict[str, Counter[str]] = {}
        self.lengths: dict[str, int] = {}
        self.doc_freq: Counter[str] = Counter()

        for doc_id, text in documents:
            tokens = tokenize(text)
            counts = Counter(tokens)
            self.doc_ids.append(doc_id)
            self.term_freqs[doc_id] = counts
            self.lengths[doc_id] = len(tokens)
            for term in counts:
                self.doc_freq[term] += 1

        self.n_docs = len(self.doc_ids)
        self.avgdl = (sum(self.lengths.values()) / self.n_docs) if self.n_docs else 0.0
        self.idf: dict[str, float] = {
            term: math.log(1 + (self.n_docs - df + 0.5) / (df + 0.5))
            for term, df in self.doc_freq.items()
        }

    def idf_weight(self, term: str) -> float:
        if self.n_docs == 0:
            return 0.0
        df = self.doc_freq.get(term, 0)
        return math.log(1 + (self.n_docs - df + 0.5) / (df + 0.5))

    def score(self, query_tokens: list[str]) -> dict[str, float]:
        scores: dict[str, float] = {}
        if not self.n_docs or not query_tokens:
            return scores
        avgdl = self.avgdl or 1.0
        for doc_id in self.doc_ids:
            tf_map = self.term_freqs[doc_id]
            length = self.lengths[doc_id] or 1
            total = 0.0
            for term in query_tokens:
                tf = tf_map.get(term, 0)
                if not tf:
                    continue
                idf = self.idf.get(term, 0.0)
                denominator = tf + self.k1 * (1 - self.b + self.b * length / avgdl)
                total += idf * (tf * (self.k1 + 1)) / denominator
            if total > 0:
                scores[doc_id] = total
        return scores
