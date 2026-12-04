"""Reproducible IR evaluation (Precision@10, Recall@10, NDCG@10, MRR) across retrieval modes.

Run standalone from the repository root:
    python -m extras.evaluation
"""

from __future__ import annotations

import math
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import pandas as pd

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from thelawala_search import RetrievalMode, SearchEngine, load_catalog_data


@dataclass(frozen=True)
class GoldenQueryCase:
    """Single rule-defined evaluation query with expected relevant SKU IDs."""

    query: str
    relevant_skus: frozenset[str]
    expect_empty: bool = False


@dataclass(frozen=True)
class QueryEvaluation:
    """Per-query IR evaluation metrics."""

    query: str
    returned_skus: tuple[str, ...]
    precision_at_k: float
    recall_at_k: float
    ndcg_at_k: float
    reciprocal_rank: float
    succeeded: bool


@dataclass(frozen=True)
class EvaluationReport:
    """Aggregated retrieval evaluation metrics across a golden query suite."""

    mode: RetrievalMode
    k: int
    total_queries: int
    precision_at_k: float
    recall_at_k: float
    ndcg_at_k: float
    mrr: float
    zero_result_rate: float
    search_success_rate: float
    per_query: tuple[QueryEvaluation, ...]


def build_golden_cases(catalog_df: pd.DataFrame) -> list[GoldenQueryCase]:
    """Construct rule-defined golden relevance judgments from the active catalog."""
    deliverable = catalog_df[catalog_df["is_in_stock"] & catalog_df["inventory_known"]]

    def skus_where(mask: pd.Series) -> frozenset[str]:
        return frozenset(deliverable.loc[mask, "sku_id"].astype(str))

    plain_milk_mask = (
        deliverable["name_norm"].str.contains(r"\bmilk\b", regex=True)
        & (deliverable["category_norm"] == "dairy & eggs")
        & ~deliverable["name_norm"].str.contains("chocolate|flavoured|powder|buttermilk", regex=True)
    )
    rice_mask = (
        deliverable["name_norm"].str.contains(r"\brice\b", regex=True)
        & (deliverable["category_norm"] == "atta, rice & dal")
    )

    return [
        GoldenQueryCase("milk", skus_where(plain_milk_mask)),
        GoldenQueryCase("paalu", skus_where(plain_milk_mask)),
        GoldenQueryCase("दूध", skus_where(plain_milk_mask)),
        GoldenQueryCase("cheapest milk", skus_where(plain_milk_mask)),
        GoldenQueryCase("rice", skus_where(rice_mask)),
        GoldenQueryCase("cheap rice", skus_where(rice_mask)),
        GoldenQueryCase("shampoo", skus_where(deliverable["name_norm"].str.contains("shampoo"))),
        GoldenQueryCase("kandi pappu", skus_where(deliverable["name_norm"].str.contains("toor dal"))),
        GoldenQueryCase("పెరుగు", skus_where(deliverable["name_norm"].str.contains(r"\bcurd\b", regex=True))),
        GoldenQueryCase("panner", skus_where(deliverable["name_norm"].str.contains("paneer"))),
        GoldenQueryCase(
            "MILK CHOCOLAATE",
            skus_where(deliverable["name_norm"].str.contains("milk chocolate")),
        ),
        GoldenQueryCase(
            "godavari milk",
            skus_where(plain_milk_mask & (deliverable["brand_norm"] == "godavari dairy")),
        ),
        GoldenQueryCase(
            "deccan gold oil",
            skus_where(
                deliverable["name_norm"].str.contains(r"\boil\b", regex=True)
                & (deliverable["brand_norm"] == "deccan gold")
            ),
        ),
        GoldenQueryCase(
            "oil under 200",
            skus_where(
                deliverable["name_norm"].str.contains(r"\boil\b", regex=True)
                & (deliverable["price"] <= 200.0)
            ),
        ),
        GoldenQueryCase(
            "ghee under 500",
            skus_where(
                deliverable["name_norm"].str.contains(r"\bghee\b", regex=True)
                & (deliverable["price"] <= 500.0)
            ),
        ),
        GoldenQueryCase(
            "atta 5kg",
            skus_where(
                deliverable["name_norm"].str.contains(r"\batta\b", regex=True)
                & (deliverable["size_unit"] == "g")
                & (deliverable["size_value"] == 5000.0)
            ),
        ),
        GoldenQueryCase("eggplant", skus_where(deliverable["name_norm"].str.contains("brinjal"))),
        GoldenQueryCase("red lentils", skus_where(deliverable["name_norm"].str.contains("masoor dal"))),
        GoldenQueryCase("munagakaya", skus_where(deliverable["name_norm"].str.contains("drumstick"))),
        GoldenQueryCase("fish", frozenset(), expect_empty=True),
        GoldenQueryCase("phone recharge", frozenset(), expect_empty=True),
        GoldenQueryCase("xyz123random", frozenset(), expect_empty=True),
        GoldenQueryCase("", frozenset(), expect_empty=True),
    ]


def evaluate_search(
    engine: SearchEngine,
    cases: Sequence[GoldenQueryCase],
    mode: RetrievalMode = "full",
    k: int = 10,
) -> EvaluationReport:
    """Evaluate SearchEngine retrieval quality on a golden query suite."""
    if not cases:
        raise ValueError("Golden query cases must not be empty.")

    per_query: list[QueryEvaluation] = []
    non_empty_expected = 0
    non_empty_zero_results = 0

    for case in cases:
        returned = tuple(engine.search(case.query, limit=k, mode=mode))
        if case.expect_empty:
            is_empty = len(returned) == 0
            score = 1.0 if is_empty else 0.0
            per_query.append(
                QueryEvaluation(
                    query=case.query,
                    returned_skus=returned,
                    precision_at_k=score,
                    recall_at_k=score,
                    ndcg_at_k=score,
                    reciprocal_rank=score,
                    succeeded=is_empty,
                )
            )
            continue

        non_empty_expected += 1
        if not returned:
            non_empty_zero_results += 1

        rel_set = case.relevant_skus
        hits = [1 if sku in rel_set else 0 for sku in returned]
        precision = (sum(hits) / len(returned)) if returned else 0.0
        recall = (sum(hits) / len(rel_set)) if rel_set else 0.0

        rr = 0.0
        for idx, hit in enumerate(hits):
            if hit:
                rr = 1.0 / (idx + 1)
                break

        dcg = sum(hit / math.log2(idx + 2) for idx, hit in enumerate(hits))
        ideal_count = min(len(rel_set), k)
        idcg = sum(1.0 / math.log2(idx + 2) for idx in range(ideal_count))
        ndcg = (dcg / idcg) if idcg > 0.0 else 0.0

        per_query.append(
            QueryEvaluation(
                query=case.query,
                returned_skus=returned,
                precision_at_k=round(precision, 4),
                recall_at_k=round(recall, 4),
                ndcg_at_k=round(ndcg, 4),
                reciprocal_rank=round(rr, 4),
                succeeded=any(hits),
            )
        )

    n = len(per_query)
    return EvaluationReport(
        mode=mode,
        k=k,
        total_queries=n,
        precision_at_k=round(sum(q.precision_at_k for q in per_query) / n, 4),
        recall_at_k=round(sum(q.recall_at_k for q in per_query) / n, 4),
        ndcg_at_k=round(sum(q.ndcg_at_k for q in per_query) / n, 4),
        mrr=round(sum(q.reciprocal_rank for q in per_query) / n, 4),
        zero_result_rate=round(
            (non_empty_zero_results / non_empty_expected) if non_empty_expected else 0.0,
            4,
        ),
        search_success_rate=round(sum(1 for q in per_query if q.succeeded) / n, 4),
        per_query=tuple(per_query),
    )


def main() -> None:
    catalog_path = _ROOT / "data" / "catalog.csv"
    inventory_path = _ROOT / "data" / "inventory.csv"
    log_path = _ROOT / "data" / "search_log.jsonl"

    df = load_catalog_data(catalog_path, inventory_path)
    engine = SearchEngine.from_files(catalog_path, inventory_path, log_path)
    cases = build_golden_cases(df)

    print(f"Golden query suite ({len(cases)} queries):")
    print(f"{'Mode':<10} {'P@10':>8} {'R@10':>8} {'NDCG@10':>8} {'MRR':>8} {'ZeroRate':>10} {'Success':>8}")
    for mode in ("lexical", "fuzzy", "hybrid", "full"):
        rep = evaluate_search(engine, cases, mode=mode)
        print(
            f"{mode:<10} {rep.precision_at_k:>8.4f} {rep.recall_at_k:>8.4f} "
            f"{rep.ndcg_at_k:>8.4f} {rep.mrr:>8.4f} {rep.zero_result_rate:>10.4f} {rep.search_success_rate:>8.4f}"
        )


if __name__ == "__main__":
    main()
