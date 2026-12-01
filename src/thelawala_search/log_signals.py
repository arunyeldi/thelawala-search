"""Historical search log intelligence and relevance signal extraction."""

from __future__ import annotations

import json
import math
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import AbstractSet

from thelawala_search.data_loader import normalize_text

SEARCH_ACTION_WEIGHTS: dict[str, float] = {
    "add_to_cart": 2.0,
    "click": 1.0,
}

BROWSE_ACTION_WEIGHTS: dict[str, float] = {
    "add_to_cart": 0.5,
    "click": 0.2,
}


@dataclass(frozen=True)
class SearchLogSignals:
    """Bounded query-specific affinity and global popularity signals."""

    query_sku_scores: dict[str, dict[str, float]] = field(default_factory=dict)
    global_sku_scores: dict[str, float] = field(default_factory=dict)
    valid_records: int = 0
    malformed_lines: int = 0

    def get_query_affinity(self, normalized_query: str, sku_id: str) -> float:
        """Return bounded [0.0, 1.0] affinity for (normalized_query, sku_id)."""
        if not normalized_query or not sku_id:
            return 0.0
        return self.query_sku_scores.get(normalized_query, {}).get(sku_id, 0.0)

    def get_global_popularity(self, sku_id: str) -> float:
        """Return bounded [0.0, 1.0] global popularity for sku_id."""
        if not sku_id:
            return 0.0
        return self.global_sku_scores.get(sku_id, 0.0)

    def get_candidate_skus(self, normalized_query: str) -> set[str]:
        """Return SKUs historically interacted with for normalized_query."""
        if not normalized_query:
            return set()
        return set(self.query_sku_scores.get(normalized_query, {}).keys())


def _normalize_log_scores(raw_weights: dict[str, float]) -> dict[str, float]:
    """Apply log1p damping and scale positive weights to [0.0, 1.0]."""
    if not raw_weights:
        return {}
    damped = {
        sku: math.log1p(weight)
        for sku, weight in raw_weights.items()
        if weight > 0.0
    }
    if not damped:
        return {}
    max_val = max(damped.values())
    if max_val <= 0.0:
        return {}
    return {sku: round(val / max_val, 6) for sku, val in damped.items()}


def load_search_log_signals(
    log_path: Path | str = Path("data/search_log.jsonl"),
    valid_skus: AbstractSet[str] | None = None,
) -> SearchLogSignals:
    """Parse search_log.jsonl and compute trustworthy relevance signals.

    Policy (B7):
    - Sponsored events (``sponsored=True``) are excluded to avoid ad-bias.
    - Organic ``search`` events (``click``, ``add_to_cart``) contribute to both
      query-specific affinity and global popularity.
    - Organic ``browse`` events contribute only to global popularity with lower
      weights.
    """
    path = Path(log_path)
    if not path.exists() or not path.is_file():
        raise FileNotFoundError(f"Search log file not found: {path}")

    raw_query_sku: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    raw_global_sku: dict[str, float] = defaultdict(float)
    valid_records = 0
    malformed_lines = 0

    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            stripped = line.strip()
            if not stripped:
                continue
            try:
                record = json.loads(stripped)
            except json.JSONDecodeError:
                malformed_lines += 1
                continue

            if not isinstance(record, dict):
                malformed_lines += 1
                continue

            events = record.get("events", [])
            if not isinstance(events, list):
                malformed_lines += 1
                continue

            valid_records += 1
            norm_query = normalize_text(record.get("query", ""))

            for event in events:
                if not isinstance(event, dict):
                    continue
                if bool(event.get("sponsored", False)):
                    continue

                sku_id = str(event.get("sku_id", "")).strip()
                if not sku_id:
                    continue
                if valid_skus is not None and sku_id not in valid_skus:
                    continue

                source = str(event.get("source", "")).strip().lower()
                action = str(event.get("action", "")).strip().lower()

                if source == "search":
                    weight = SEARCH_ACTION_WEIGHTS.get(action, 0.0)
                    if weight > 0.0:
                        raw_global_sku[sku_id] += weight
                        if norm_query:
                            raw_query_sku[norm_query][sku_id] += weight
                elif source == "browse":
                    weight = BROWSE_ACTION_WEIGHTS.get(action, 0.0)
                    if weight > 0.0:
                        raw_global_sku[sku_id] += weight

    query_sku_scores = {
        query: _normalize_log_scores(sku_weights)
        for query, sku_weights in raw_query_sku.items()
    }
    query_sku_scores = {q: scores for q, scores in query_sku_scores.items() if scores}
    global_sku_scores = _normalize_log_scores(raw_global_sku)

    return SearchLogSignals(
        query_sku_scores=query_sku_scores,
        global_sku_scores=global_sku_scores,
        valid_records=valid_records,
        malformed_lines=malformed_lines,
    )
