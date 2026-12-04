"""Optional search-log analytics and live evaluation view for Streamlit."""

from __future__ import annotations

import json
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import streamlit as st

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from extras.evaluation import build_golden_cases, evaluate_search
from thelawala_search import SearchEngine, load_catalog_data, RetrievalMode


@dataclass(frozen=True)
class SearchLogSummary:
    """Aggregated statistics from historical search_log.jsonl."""

    total_searches: int
    successful_searches: int
    zero_result_searches: int
    blank_queries: int
    malformed_lines: int
    total_events: int
    organic_search_clicks: int
    organic_search_carts: int
    browse_events: int
    sponsored_events: int
    top_queries: tuple[tuple[str, int], ...]

    @property
    def search_success_rate(self) -> float:
        if self.total_searches <= 0:
            return 0.0
        return round(self.successful_searches / self.total_searches, 4)


def summarize_search_log(
    log_path: Path | str = Path("data/search_log.jsonl"),
    top_n: int = 10,
) -> SearchLogSummary:
    """Compute historical search and event attribution summary from search_log.jsonl."""
    path = Path(log_path)
    if not path.exists() or not path.is_file():
        raise FileNotFoundError(f"Search log file not found: {path}")

    total_searches = 0
    zero_result_searches = 0
    blank_queries = 0
    malformed_lines = 0
    total_events = 0
    organic_search_clicks = 0
    organic_search_carts = 0
    browse_events = 0
    sponsored_events = 0
    query_counts: Counter[str] = Counter()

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

            total_searches += 1
            raw_q = str(record.get("query", "")).strip()
            if not raw_q:
                blank_queries += 1
            else:
                query_counts[raw_q] += 1

            if record.get("results_count") == 0:
                zero_result_searches += 1

            events = record.get("events", [])
            if isinstance(events, list):
                for ev in events:
                    if not isinstance(ev, dict):
                        continue
                    total_events += 1
                    if bool(ev.get("sponsored", False)):
                        sponsored_events += 1
                        continue
                    source = str(ev.get("source", "")).strip().lower()
                    action = str(ev.get("action", "")).strip().lower()
                    if source == "browse":
                        browse_events += 1
                    elif source == "search":
                        if action == "click":
                            organic_search_clicks += 1
                        elif action == "add_to_cart":
                            organic_search_carts += 1

    return SearchLogSummary(
        total_searches=total_searches,
        successful_searches=max(0, total_searches - zero_result_searches),
        zero_result_searches=zero_result_searches,
        blank_queries=blank_queries,
        malformed_lines=malformed_lines,
        total_events=total_events,
        organic_search_clicks=organic_search_clicks,
        organic_search_carts=organic_search_carts,
        browse_events=browse_events,
        sponsored_events=sponsored_events,
        top_queries=tuple(query_counts.most_common(max(1, top_n))),
    )


def render_analytics_expander(
    engine: SearchEngine,
    catalog_path: Path,
    inventory_path: Path,
    log_path: Path,
) -> None:
    """Optional Streamlit expander showing evaluation metrics and log summary."""
    with st.expander("Optional Extra: Retrieval Quality & Historical Log Analytics", expanded=False):
        df = load_catalog_data(catalog_path, inventory_path)
        cases = build_golden_cases(df)
        eval_rows = []
        for mode in ("lexical", "fuzzy", "hybrid", "full"):
            typed_mode: RetrievalMode = mode
            report = evaluate_search(engine, cases, mode=typed_mode)
            eval_rows.append(
                {
                    "Mode": mode.title(),
                    "Precision@10": report.precision_at_k,
                    "Recall@10": report.recall_at_k,
                    "NDCG@10": report.ndcg_at_k,
                    "MRR": report.mrr,
                    "Zero-Result Rate": report.zero_result_rate,
                    "Success Rate": report.search_success_rate,
                }
            )
        st.subheader("Retrieval Quality (23 Rule-Defined Queries)")
        st.dataframe(eval_rows, use_container_width=True, hide_index=True)

        if log_path.exists():
            summary = summarize_search_log(log_path)
            st.subheader("Historical Search Log Snapshot")
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Total Searches", f"{summary.total_searches:,}")
            c2.metric("Zero-Result Searches", f"{summary.zero_result_searches:,}")
            c3.metric("Historical Success Rate", f"{summary.search_success_rate * 100:.1f}%")
            c4.metric("Sponsored Excluded", f"{summary.sponsored_events:,}")
