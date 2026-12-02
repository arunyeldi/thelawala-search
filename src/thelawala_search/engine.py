"""Core hybrid search engine for Thelawala Grocery Search."""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Sequence

import pandas as pd
from rapidfuzz import fuzz

from thelawala_search.data_loader import load_catalog_data, normalize_text
from thelawala_search.log_signals import SearchLogSignals, load_search_log_signals
from thelawala_search.query_parser import ParsedQuery, parse_query

RetrievalMode = Literal["full", "hybrid", "fuzzy", "lexical"]

_TOKEN_RE = re.compile(r"[^\s.,!?;:\"'()\[\]{}/\\|<>@#$%^&*~`+=_-]+")

_FIELD_WEIGHTS: dict[str, float] = {
    "name": 3.0,
    "brand": 2.0,
    "category": 1.0,
    "description": 1.0,
}
_BM25_K1 = 1.5
_BM25_B = 0.75
_FUZZY_THRESHOLD = 82.0
_MAX_RESULTS = 10

_BAKERY_OR_CHOC_TERMS: frozenset[str] = frozenset(
    {"chocolate", "bread", "rusk", "biscuit", "cake", "cookie"}
)
_FLAVORED_OR_POWDER_TERMS: frozenset[str] = frozenset(
    {"flavoured", "flavored", "powder"}
)


@dataclass(frozen=True)
class SearchResult:
    """Public search result item with product and availability metadata."""

    sku_id: str
    name: str
    brand: str
    category: str
    size: str
    price: float
    supplier: str
    stock_status: str
    is_in_stock: bool
    restock_eta: str | None
    score: float


@dataclass(frozen=True, slots=True)
class _IndexedProduct:
    """Lightweight precomputed product record for fast query-time scoring."""

    sku_id: str
    name: str
    brand: str
    category: str
    size: str
    price: float
    supplier: str
    stock_status: str
    is_in_stock: bool
    restock_eta: str | None
    name_norm: str
    brand_norm: str
    name_brand_norm: str
    name_tokens: frozenset[str]
    is_private_label: bool
    size_value: float | None
    size_unit: str | None
    weighted_tf: dict[str, float]
    doc_length: float


def _tokenize(text: str) -> list[str]:
    """Tokenize already-normalized text."""
    if not text:
        return []
    return _TOKEN_RE.findall(text)


class SearchEngine:
    """Local hybrid search engine combining BM25, RapidFuzz, logs, and business rules."""

    def __init__(
        self,
        catalog_df: pd.DataFrame,
        log_signals: SearchLogSignals | None = None,
    ) -> None:
        self._log_signals = log_signals or SearchLogSignals()
        self._products: list[_IndexedProduct] = []
        self._inverted_index: dict[str, tuple[int, ...]] = {}
        self._idf: dict[str, float] = {}
        self._avg_doc_length: float = 1.0
        self._known_brands: tuple[str, ...] = ()
        self._categories: tuple[str, ...] = ()
        self._suggestion_terms: tuple[str, ...] = ()
        self._build_index(catalog_df)

    @classmethod
    def from_files(
        cls,
        catalog_path: Path | str = Path("data/catalog.csv"),
        inventory_path: Path | str = Path("data/inventory.csv"),
        log_path: Path | str | None = Path("data/search_log.jsonl"),
    ) -> SearchEngine:
        """Load datasets from disk and initialize the search index once."""
        catalog_df = load_catalog_data(catalog_path, inventory_path)
        signals: SearchLogSignals | None = None
        if log_path is not None and Path(log_path).exists():
            valid_skus = set(catalog_df["sku_id"])
            signals = load_search_log_signals(log_path, valid_skus=valid_skus)
        return cls(catalog_df=catalog_df, log_signals=signals)

    @property
    def product_count(self) -> int:
        """Return the number of indexed active/unknown-stock products."""
        return len(self._products)

    @property
    def known_brands(self) -> tuple[str, ...]:
        """Return distinct normalized brands present in the catalog."""
        return self._known_brands

    @property
    def categories(self) -> tuple[str, ...]:
        """Return distinct display category names present in the catalog."""
        return self._categories

    def _build_index(self, catalog_df: pd.DataFrame) -> None:
        """Build lightweight product records, inverted index, and BM25 IDF."""
        postings: dict[str, list[int]] = defaultdict(list)
        brands: set[str] = set()
        total_length = 0.0

        for idx, row in enumerate(catalog_df.itertuples(index=False)):
            name_toks = _tokenize(row.name_norm)
            brand_toks = _tokenize(row.brand_norm)
            cat_toks = _tokenize(row.category_norm)
            desc_toks = _tokenize(row.description_norm)

            weighted_tf: dict[str, float] = defaultdict(float)
            for field_name, toks in (
                ("name", name_toks),
                ("brand", brand_toks),
                ("category", cat_toks),
                ("description", desc_toks),
            ):
                weight = _FIELD_WEIGHTS[field_name]
                for tok, count in Counter(toks).items():
                    weighted_tf[tok] += weight * count

            doc_length = sum(weighted_tf.values())
            total_length += doc_length

            for tok in weighted_tf:
                postings[tok].append(idx)

            if row.brand_norm:
                brands.add(row.brand_norm)

            size_val = None if pd.isna(row.size_value) else float(row.size_value)
            size_unit = None if pd.isna(row.size_unit) else str(row.size_unit)
            restock_eta = (
                None if row.restock_eta is None or pd.isna(row.restock_eta) else str(row.restock_eta)
            )

            self._products.append(
                _IndexedProduct(
                    sku_id=str(row.sku_id),
                    name=str(row.name),
                    brand=str(row.brand),
                    category=str(row.category),
                    size=str(row.size),
                    price=float(row.price),
                    supplier=str(row.supplier),
                    stock_status=str(row.stock_status),
                    is_in_stock=bool(row.is_in_stock),
                    restock_eta=restock_eta,
                    name_norm=str(row.name_norm),
                    brand_norm=str(row.brand_norm),
                    name_brand_norm=f"{row.name_norm} {row.brand_norm}".strip(),
                    name_tokens=frozenset(name_toks),
                    is_private_label=bool(row.is_private_label),
                    size_value=size_val,
                    size_unit=size_unit,
                    weighted_tf=dict(weighted_tf),
                    doc_length=doc_length,
                )
            )

        num_docs = len(self._products)
        self._avg_doc_length = (total_length / num_docs) if num_docs > 0 else 1.0
        if self._avg_doc_length <= 0.0:
            self._avg_doc_length = 1.0

        self._inverted_index = {tok: tuple(doc_ids) for tok, doc_ids in postings.items()}
        self._idf = {
            tok: math.log(1.0 + (num_docs - len(doc_ids) + 0.5) / (len(doc_ids) + 0.5))
            for tok, doc_ids in self._inverted_index.items()
        }
        self._known_brands = tuple(sorted(brands))
        self._categories = tuple(sorted({prod.category for prod in self._products if prod.category}))

        seen_terms: set[str] = set()
        suggestions: list[str] = []
        for term in (
            *(prod.name_norm for prod in self._products),
            *sorted(brands),
            *(prod.category.lower() for prod in self._products if prod.category),
            *sorted(self._log_signals.query_sku_scores.keys()),
        ):
            cleaned = term.strip()
            if cleaned and cleaned not in seen_terms:
                seen_terms.add(cleaned)
                suggestions.append(cleaned)
        self._suggestion_terms = tuple(suggestions)

    def _compute_bm25(self, parsed: ParsedQuery) -> dict[int, float]:
        """Compute field-weighted BM25 scores for candidate documents."""
        scores: dict[int, float] = defaultdict(float)
        avg_dl = self._avg_doc_length

        for tok in set(parsed.tokens):
            doc_ids = self._inverted_index.get(tok)
            if not doc_ids:
                continue
            idf = self._idf[tok]
            for doc_id in doc_ids:
                prod = self._products[doc_id]
                tf = prod.weighted_tf[tok]
                denom = tf + _BM25_K1 * (1.0 - _BM25_B + _BM25_B * (prod.doc_length / avg_dl))
                scores[doc_id] += idf * (tf * (_BM25_K1 + 1.0)) / denom
        return dict(scores)

    def _compute_fuzzy_scores(
        self,
        parsed: ParsedQuery,
        bm25_scores: dict[int, float],
    ) -> dict[int, float]:
        """Match out-of-vocabulary query tokens against catalog vocabulary via RapidFuzz."""
        missing_tokens = [
            tok for tok in set(parsed.tokens)
            if tok not in self._inverted_index and len(tok) >= 3
        ]
        if not missing_tokens:
            return {}

        fuzzy_scores: dict[int, float] = defaultdict(float)
        vocab = self._inverted_index.keys()
        for q_tok in missing_tokens:
            best_matches: list[tuple[str, float]] = []
            for v_tok in vocab:
                if abs(len(q_tok) - len(v_tok)) > 3:
                    continue
                sim = fuzz.ratio(q_tok, v_tok)
                if sim >= _FUZZY_THRESHOLD:
                    best_matches.append((v_tok, sim))

            for v_tok, sim in best_matches:
                weight = (sim / 100.0) * 3.0
                for doc_id in self._inverted_index[v_tok]:
                    # Prefer matches where the fuzzy token appears in name or brand
                    prod = self._products[doc_id]
                    if v_tok in prod.name_tokens or v_tok in prod.brand_norm:
                        fuzzy_scores[doc_id] = max(fuzzy_scores[doc_id], weight)
                    else:
                        fuzzy_scores[doc_id] = max(fuzzy_scores[doc_id], weight * 0.5)
        return dict(fuzzy_scores)

    def _business_score(self, prod: _IndexedProduct, parsed: ParsedQuery) -> float:
        """Compute B1, B4, B5, and B7 business-rule score adjustments."""
        adj = 0.0

        # B1: Customer brand preference vs private label
        if parsed.brand is not None:
            if prod.brand_norm == parsed.brand:
                adj += 4.5
            else:
                adj -= 2.0
        elif prod.is_private_label:
            adj += 0.45

        # B4: Compatible pack-size proximity boost
        if (
            parsed.target_size_value is not None
            and parsed.target_size_unit is not None
            and prod.size_unit == parsed.target_size_unit
            and prod.size_value is not None
            and parsed.target_size_value > 0
        ):
            rel_diff = abs(prod.size_value - parsed.target_size_value) / parsed.target_size_value
            if rel_diff <= 0.05:
                adj += 2.2
            elif rel_diff <= 0.25:
                adj += 0.8

        # B5: Generic milk searches prioritize plain dairy milk
        if parsed.is_milk_query and not parsed.wants_flavored_milk:
            if prod.name_tokens & _BAKERY_OR_CHOC_TERMS:
                adj -= 4.0
            elif prod.name_tokens & _FLAVORED_OR_POWDER_TERMS:
                adj -= 2.5
            elif "milk" in prod.name_tokens:
                adj += 2.0

        # B7: Historical search signals (bounded)
        query_aff = max(
            self._log_signals.get_query_affinity(parsed.normalized_query, prod.sku_id),
            self._log_signals.get_query_affinity(parsed.expanded_query, prod.sku_id),
        )
        global_pop = self._log_signals.get_global_popularity(prod.sku_id)
        adj += 1.2 * query_aff + 0.35 * global_pop

        return adj

    def search_detailed(
        self,
        query: str | None,
        limit: int = _MAX_RESULTS,
        mode: RetrievalMode = "full",
    ) -> tuple[ParsedQuery, list[SearchResult]]:
        """Execute search in the requested retrieval mode and return ranked results."""
        capped_limit = max(1, min(limit, _MAX_RESULTS))
        if mode in {"lexical", "fuzzy"}:
            norm = normalize_text(query)
            raw_tokens = tuple(tok for tok in _tokenize(norm) if tok)
            parsed = ParsedQuery(
                raw_query="" if query is None else str(query),
                normalized_query=norm,
                expanded_query=norm,
                tokens=raw_tokens,
            )
        else:
            parsed = parse_query(query, self._known_brands)

        if not parsed.tokens:
            return parsed, []

        bm25_scores = self._compute_bm25(parsed)
        fuzzy_scores = (
            {}
            if mode == "lexical"
            else self._compute_fuzzy_scores(parsed, bm25_scores)
        )

        candidate_ids = set(bm25_scores.keys()) | set(fuzzy_scores.keys())
        if not candidate_ids:
            return parsed, []

        base_text_scores: dict[int, float] = {
            doc_id: bm25_scores.get(doc_id, 0.0) + fuzzy_scores.get(doc_id, 0.0)
            for doc_id in candidate_ids
        }

        if mode != "full":
            ranked_raw = sorted(
                (
                    (doc_id, base_text_scores[doc_id], self._products[doc_id])
                    for doc_id in candidate_ids
                ),
                key=lambda item: (-round(item[1], 6), item[2].price, item[2].sku_id),
            )
            results = [
                SearchResult(
                    sku_id=prod.sku_id,
                    name=prod.name,
                    brand=prod.brand,
                    category=prod.category,
                    size=prod.size,
                    price=prod.price,
                    supplier=prod.supplier,
                    stock_status=prod.stock_status,
                    is_in_stock=prod.is_in_stock,
                    restock_eta=prod.restock_eta,
                    score=round(score, 4),
                )
                for _, score, prod in ranked_raw[:capped_limit]
            ]
            return parsed, results

        # B3: Hard budget filtering
        filtered_ids: list[int] = []
        for doc_id in candidate_ids:
            price = self._products[doc_id].price
            if parsed.max_price is not None and price > parsed.max_price:
                continue
            if parsed.min_price is not None and price < parsed.min_price:
                continue
            filtered_ids.append(doc_id)

        if not filtered_ids:
            return parsed, []

        # For price-oriented queries (e.g. "cheap rice"), keep strongly matching
        # candidates so tangentially matching items don't outrank core matches.
        if parsed.sort_by_price:
            max_text = max(base_text_scores[doc_id] for doc_id in filtered_ids)
            if max_text > 0.0:
                threshold = 0.6 * max_text
                strong_ids = [
                    doc_id for doc_id in filtered_ids if base_text_scores[doc_id] >= threshold
                ]
                if strong_ids:
                    filtered_ids = strong_ids

        scored: list[tuple[int, float, _IndexedProduct]] = []
        for doc_id in filtered_ids:
            prod = self._products[doc_id]
            total_score = base_text_scores[doc_id] + self._business_score(prod, parsed)
            scored.append((doc_id, total_score, prod))

        # B2 & B6: Inventory tiering first, then relevance (or price for cheap queries)
        if parsed.sort_by_price:
            scored.sort(
                key=lambda item: (
                    0 if item[2].is_in_stock else 1,
                    item[2].price,
                    -round(item[1], 6),
                    item[2].sku_id,
                )
            )
        else:
            scored.sort(
                key=lambda item: (
                    0 if item[2].is_in_stock else 1,
                    -round(item[1], 6),
                    item[2].price,
                    item[2].sku_id,
                )
            )

        results = [
            SearchResult(
                sku_id=prod.sku_id,
                name=prod.name,
                brand=prod.brand,
                category=prod.category,
                size=prod.size,
                price=prod.price,
                supplier=prod.supplier,
                stock_status=prod.stock_status,
                is_in_stock=prod.is_in_stock,
                restock_eta=prod.restock_eta,
                score=round(score, 4),
            )
            for _, score, prod in scored[:capped_limit]
        ]
        return parsed, results

    def search(
        self,
        query: str | None,
        limit: int = _MAX_RESULTS,
        mode: RetrievalMode = "full",
    ) -> list[str]:
        """Return at most 10 ranked catalog SKU IDs for the given query."""
        _, results = self.search_detailed(query, limit=limit, mode=mode)
        return [item.sku_id for item in results]

    def suggest_queries(self, prefix: str | None, limit: int = 6) -> list[str]:
        """Return fast prefix, substring, and typo-tolerant query suggestions."""
        capped = max(1, min(limit, 12))
        norm = normalize_text(prefix)
        if not norm:
            return list(self._suggestion_terms[:capped])

        prefix_matches: list[str] = []
        substr_matches: list[str] = []
        for term in self._suggestion_terms:
            if term.startswith(norm):
                prefix_matches.append(term)
            elif norm in term:
                substr_matches.append(term)

        combined = prefix_matches + substr_matches
        if len(combined) >= capped:
            return combined[:capped]

        seen = set(combined)
        fuzzy_ranked: list[tuple[float, str]] = []
        for term in self._suggestion_terms:
            if term in seen:
                continue
            sim = fuzz.ratio(norm, term)
            if sim >= 72.0:
                fuzzy_ranked.append((sim, term))
        fuzzy_ranked.sort(key=lambda item: (-item[0], item[1]))
        for _, term in fuzzy_ranked:
            combined.append(term)
            if len(combined) >= capped:
                break
        return combined[:capped]

    def suggest_recovery(self, query: str | None, limit: int = 5) -> list[str]:
        """Suggest relaxed or related queries when a search yields zero results."""
        capped = max(1, min(limit, 8))
        parsed = parse_query(query, self._known_brands)
        suggestions: list[str] = []

        # If a budget constraint caused 0 results, suggest the unconstrained query
        if (parsed.max_price is not None or parsed.min_price is not None) and parsed.tokens:
            relaxed = " ".join(parsed.tokens)
            if self.search(relaxed, limit=1):
                suggestions.append(relaxed)

        # Add fuzzy-nearest catalog/popular terms for each query token
        for tok in parsed.tokens:
            for candidate in self.suggest_queries(tok, limit=capped):
                if candidate not in suggestions and self.search(candidate, limit=1):
                    suggestions.append(candidate)
                if len(suggestions) >= capped:
                    return suggestions

        if not suggestions:
            for starter in ("milk", "rice", "toor dal", "sunflower oil", "atta"):
                if self.search(starter, limit=1):
                    suggestions.append(starter)
                if len(suggestions) >= capped:
                    break
        return suggestions[:capped]


@dataclass(frozen=True)
class GoldenQueryCase:
    """Single golden evaluation query with rule-defined relevant SKU IDs."""

    query: str
    relevant_skus: frozenset[str]
    graded_relevance: dict[str, float] | None = None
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
    """Aggregated retrieval evaluation metrics across a golden query set."""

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


def evaluate_search(
    engine: SearchEngine,
    cases: Sequence[GoldenQueryCase],
    mode: RetrievalMode = "full",
    k: int = _MAX_RESULTS,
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

        gains_map = case.graded_relevance or {sku: 1.0 for sku in rel_set}
        dcg = sum(
            gains_map.get(sku, 0.0) / math.log2(idx + 2)
            for idx, sku in enumerate(returned)
        )
        ideal_gains = sorted(gains_map.values(), reverse=True)[:k]
        idcg = sum(g / math.log2(idx + 2) for idx, g in enumerate(ideal_gains))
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
