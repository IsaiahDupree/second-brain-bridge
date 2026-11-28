"""Verbatim score_ranked_pages from claude-obsidian; see UPSTREAM.md."""

from typing import Any, Sequence


def score_ranked_pages(ranked: Sequence[str], expected: Sequence[str], *, mrr_depth: int = 10) -> dict[str, Any]:
    """Macro recall input and reciprocal rank, with empty gold kept separate."""

    unique = list(dict.fromkeys(ranked))
    gold = set(expected)
    if not gold:
        return {"recall_at_1": None, "recall_at_5": None, "recall_at_10": None,
                "reciprocal_rank": None, "first_relevant_rank": None,
                "unanswerable_correct": not unique}
    first = next((rank for rank, page in enumerate(unique[:mrr_depth], 1) if page in gold), None)
    return {
        **{f"recall_at_{cutoff}": len(set(unique[:cutoff]) & gold) / len(gold) for cutoff in (1, 5, 10)},
        "reciprocal_rank": 1 / first if first is not None else 0.0,
        "first_relevant_rank": first,
        "unanswerable_correct": None,
    }
