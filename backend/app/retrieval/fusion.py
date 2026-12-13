"""Reciprocal Rank Fusion (Cormack et al., 2009).

score(d) = sum over rankings r of 1 / (k + rank_r(d)), rank starting at 1.
Only ranks matter, so BM25 and cosine scores (different scales) fuse safely.
"""

from __future__ import annotations

from typing import Sequence

from app.retrieval.pinecone_store import Hit


def reciprocal_rank_fusion(rankings: Sequence[Sequence[Hit]], k: int = 60) -> list[Hit]:
    scores: dict[str, float] = {}
    best: dict[str, Hit] = {}
    first_seen: dict[str, tuple[int, int]] = {}
    for r_index, ranking in enumerate(rankings):
        seen_here: set[str] = set()
        for rank, hit in enumerate(ranking, start=1):
            if hit.id in seen_here:  # ignore duplicates inside one ranking
                continue
            seen_here.add(hit.id)
            scores[hit.id] = scores.get(hit.id, 0.0) + 1.0 / (k + rank)
            best.setdefault(hit.id, hit)
            first_seen.setdefault(hit.id, (rank, r_index))
    ordered = sorted(scores, key=lambda i: (-scores[i], first_seen[i]))
    return [Hit(id=i, score=scores[i], fields=best[i].fields) for i in ordered]
