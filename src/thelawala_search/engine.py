"""Core hybrid search engine for Thelawala Grocery Search."""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import pandas as pd
from rapidfuzz import fuzz

from .data_loader import load_catalog_data, normalize_text
from .log_signals import SearchLogSignals, load_search_log_signals
from .query_parser import ParsedQuery, parse_query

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
    {"chocolate", "bread", "rusk", "biscuit", "biscuits", "cake", "cookie", "cookies"}
)
_FLAVORED_OR_POWDER_TERMS: frozenset[str] = frozenset(
    {"flavoured", "flavored", "powder", "buttermilk"}
)
_RICE_DERIVATIVE_TERMS: frozenset[str] = frozenset(
    {"flour", "bran", "oil", "cereal"}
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
    stock_qty: int = 0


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
    stock_qty: int
    inventory_known: bool
    restock_eta: str | None
    name_norm: str
    brand_norm: str
    category_norm: str
    name_tokens: frozenset[str]
    searchable_tokens: frozenset[str]
    is_private_label: bool
    size_value: float | None
    size_unit: str | None
    dedup_key: str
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
        """Return the number of indexed active products."""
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
        """Build lightweight product records, inverted index, and BM25 IDF once."""
        postings: dict[str, list[int]] = defaultdict(list)
        brands: set[str] = set()
        total_length = 0.0

        for row in catalog_df.itertuples(index=False):
            # B6: Exclude unknown-inventory SKUs from customer-facing search index
            inventory_known = bool(getattr(row, "inventory_known", True))
            stock_status = str(row.stock_status)
            if not inventory_known or stock_status in {"discontinued", "unknown"}:
                continue

            idx = len(self._products)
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
            dedup_key = str(getattr(row, "dedup_key", "") or "")

            self._products.append(
                _IndexedProduct(
                    sku_id=str(row.sku_id),
                    name=str(row.name),
                    brand=str(row.brand),
                    category=str(row.category),
                    size=str(row.size),
                    price=float(row.price),
                    supplier=str(row.supplier),
                    stock_status=stock_status,
                    is_in_stock=bool(row.is_in_stock),
                    stock_qty=int(getattr(row, "stock_qty", 0) or 0),
                    inventory_known=inventory_known,
                    restock_eta=restock_eta,
                    name_norm=str(row.name_norm),
                    brand_norm=str(row.brand_norm),
                    category_norm=str(row.category_norm),
                    name_tokens=frozenset(name_toks),
                    searchable_tokens=frozenset(name_toks) | frozenset(brand_toks) | frozenset(cat_toks),
                    is_private_label=bool(row.is_private_label),
                    size_value=size_val,
                    size_unit=size_unit,
                    dedup_key=dedup_key,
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

    def _compute_bm25(self, tokens: tuple[str, ...]) -> dict[int, float]:
        """Compute field-weighted BM25 scores for candidate documents."""
        scores: dict[int, float] = defaultdict(float)
        avg_dl = self._avg_doc_length

        for tok in set(tokens):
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
        tokens: tuple[str, ...],
    ) -> tuple[dict[int, float], dict[int, int]]:
        """Match out-of-vocabulary query tokens against catalog vocabulary via RapidFuzz."""
        missing_tokens = [
            tok for tok in set(tokens)
            if tok not in self._inverted_index and tok.isascii() and len(tok) >= 3
        ]
        if not missing_tokens:
            return {}, {}

        fuzzy_scores: dict[int, float] = defaultdict(float)
        fuzzy_hits: dict[int, set[str]] = defaultdict(set)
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
                    prod = self._products[doc_id]
                    fuzzy_hits[doc_id].add(q_tok)
                    if v_tok in prod.name_tokens or v_tok in prod.brand_norm:
                        fuzzy_scores[doc_id] = max(fuzzy_scores[doc_id], weight)
                    else:
                        fuzzy_scores[doc_id] = max(fuzzy_scores[doc_id], weight * 0.5)

        return dict(fuzzy_scores), {doc_id: len(hits) for doc_id, hits in fuzzy_hits.items()}

    def _business_score(
        self,
        prod: _IndexedProduct,
        parsed: ParsedQuery,
        non_brand_tokens: tuple[str, ...],
        coverage: float,
    ) -> float:
        """Compute coverage, phrase, and B1/B4/B5/B7 business-rule score adjustments."""
        adj = 0.0

        # Phrase and token-coverage reinforcement for multi-word queries
        if non_brand_tokens:
            adj += 1.8 * coverage
            phrase = " ".join(non_brand_tokens)
            if len(non_brand_tokens) >= 2 and phrase in prod.name_norm:
                adj += 2.2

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

        # B5: Generic milk searches prioritize plain dairy milk over chocolate/bakery/powder
        if parsed.is_milk_query and not parsed.wants_flavored_milk:
            if prod.name_tokens & _BAKERY_OR_CHOC_TERMS or prod.category_norm == "bakery & snacks":
                adj -= 4.0
            elif prod.name_tokens & _FLAVORED_OR_POWDER_TERMS:
                adj -= 2.5
            elif "milk" in prod.name_tokens and prod.category_norm == "dairy & eggs":
                adj += 2.2

        # Generic rice searches prioritize grain rice over rice flour / rice bran oil / baby cereal
        if "rice" in non_brand_tokens and not (set(parsed.tokens) & _RICE_DERIVATIVE_TERMS):
            if prod.name_tokens & _RICE_DERIVATIVE_TERMS:
                adj -= 3.5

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

        bm25_scores = self._compute_bm25(parsed.tokens)
        if mode == "lexical":
            fuzzy_scores, fuzzy_hit_counts = {}, {}
        else:
            fuzzy_scores, fuzzy_hit_counts = self._compute_fuzzy_scores(parsed.tokens)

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
                    stock_qty=prod.stock_qty,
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

        brand_tokens = set(parsed.brand.split()) if parsed.brand else set()
        non_brand_tokens = tuple(tok for tok in parsed.tokens if tok not in brand_tokens)

        # When strong product-name matches exist (e.g. "ghee", "atta", "rice"),
        # exclude bucket-category-only matches (like Oil in "Oils & Ghee" for "ghee",
        # or Sugar in "Atta, Rice & Dal" for "atta"). Pure category queries like
        # "beverages" or "dairy" have < 3 name matches and keep category results.
        if non_brand_tokens:
            name_matching_ids = [
                doc_id for doc_id in filtered_ids
                if any(tok in self._products[doc_id].name_tokens for tok in non_brand_tokens)
                or fuzzy_hit_counts.get(doc_id, 0) > 0
            ]
            if len(name_matching_ids) >= 3:
                filtered_ids = name_matching_ids

        # For multi-word queries (e.g. "toor dal", "masoor dal", "milk chocolate"),
        # prefer full-coverage matches when >= 3 exist so unrelated partial matches
        # (like Moong Dal for "kandi pappu") don't dilute top results.
        if len(non_brand_tokens) >= 2:
            full_match_ids = [
                doc_id for doc_id in filtered_ids
                if (
                    sum(1 for tok in non_brand_tokens if tok in self._products[doc_id].searchable_tokens)
                    + fuzzy_hit_counts.get(doc_id, 0)
                ) >= len(non_brand_tokens)
            ]
            if len(full_match_ids) >= 3:
                filtered_ids = full_match_ids

        # For price-oriented queries (e.g. "cheap rice", "cheapest milk"), restrict to
        # strong name-matching candidates so tangentially matching items don't win on price.
        if parsed.sort_by_price:
            if non_brand_tokens:
                name_matched_ids = [
                    doc_id for doc_id in filtered_ids
                    if any(tok in self._products[doc_id].name_tokens for tok in non_brand_tokens)
                    or fuzzy_hit_counts.get(doc_id, 0) > 0
                ]
                if name_matched_ids:
                    filtered_ids = name_matched_ids

            if parsed.is_milk_query and not parsed.wants_flavored_milk:
                plain_milk_ids = [
                    doc_id for doc_id in filtered_ids
                    if not (self._products[doc_id].name_tokens & _BAKERY_OR_CHOC_TERMS)
                    and not (self._products[doc_id].name_tokens & _FLAVORED_OR_POWDER_TERMS)
                    and self._products[doc_id].category_norm != "bakery & snacks"
                ]
                if plain_milk_ids:
                    filtered_ids = plain_milk_ids

            if "rice" in non_brand_tokens and not (set(parsed.tokens) & _RICE_DERIVATIVE_TERMS):
                plain_rice_ids = [
                    doc_id for doc_id in filtered_ids
                    if not (self._products[doc_id].name_tokens & _RICE_DERIVATIVE_TERMS)
                    and self._products[doc_id].category_norm == "atta, rice & dal"
                ]
                if plain_rice_ids:
                    filtered_ids = plain_rice_ids

            max_text = max(base_text_scores[doc_id] for doc_id in filtered_ids)
            if max_text > 0.0:
                threshold = 0.70 * max_text
                strong_ids = [
                    doc_id for doc_id in filtered_ids if base_text_scores[doc_id] >= threshold
                ]
                if strong_ids:
                    filtered_ids = strong_ids

        scored: list[tuple[int, float, _IndexedProduct]] = []
        for doc_id in filtered_ids:
            prod = self._products[doc_id]
            if non_brand_tokens:
                exact_hits = sum(1 for tok in non_brand_tokens if tok in prod.searchable_tokens)
                f_hits = fuzzy_hit_counts.get(doc_id, 0)
                total_hits = min(len(non_brand_tokens), exact_hits + f_hits)
                if total_hits == 0:
                    continue
                coverage = total_hits / len(non_brand_tokens)
            else:
                coverage = 1.0

            total_score = (base_text_scores[doc_id] * (0.65 + 0.55 * coverage)) + self._business_score(
                prod, parsed, non_brand_tokens, coverage
            )
            scored.append((doc_id, total_score, prod))

        if not scored:
            return parsed, []

        # B2 & B6: In-stock tier first, then relevance (or price for cheapest queries)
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

        # Deduplicate near-identical catalog twins (same product + brand + pack size)
        # so duplicate entries don't crowd the top 10 slots.
        results: list[SearchResult] = []
        seen_dedup_keys: set[str] = set()
        for _, score, prod in scored:
            if prod.dedup_key and prod.dedup_key in seen_dedup_keys:
                continue
            if prod.dedup_key:
                seen_dedup_keys.add(prod.dedup_key)
            results.append(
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
                    stock_qty=prod.stock_qty,
                )
            )
            if len(results) >= capped_limit:
                break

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

    def search_with_details(self, query: str | None, limit: int = _MAX_RESULTS) -> list[dict[str, Any]]:
        """Return detailed product dictionaries for UI and inspection callers."""
        _, results = self.search_detailed(query, limit=limit, mode="full")
        return [
            {
                "sku_id": item.sku_id,
                "name": item.name,
                "brand": item.brand,
                "category": item.category,
                "size": item.size,
                "price": item.price,
                "supplier": item.supplier,
                "in_stock": item.is_in_stock,
                "stock_qty": item.stock_qty,
                "restock_eta": item.restock_eta,
                "score": item.score,
            }
            for item in results
        ]

    @property
    def parser(self) -> _ParserAdapter:
        """Expose a .parse(query) adapter compatible with the Streamlit app."""
        return _ParserAdapter(self._known_brands)


@dataclass(frozen=True)
class _ParsedView:
    """Compatibility view exposing legacy attribute names alongside ParsedQuery."""

    raw_query: str
    normalized_query: str
    expanded_query: str
    explicit_brand: str | None
    min_price: float | None
    max_price: float | None
    target_size_val: float | None
    target_size_unit: str | None


class _ParserAdapter:
    """Lightweight adapter providing engine.parser.parse(query)."""

    def __init__(self, known_brands: tuple[str, ...]) -> None:
        self._known_brands = known_brands

    def parse(self, query: str | None) -> _ParsedView:
        p = parse_query(query, self._known_brands)
        return _ParsedView(
            raw_query=p.raw_query,
            normalized_query=p.normalized_query,
            expanded_query=p.expanded_query,
            explicit_brand=p.brand,
            min_price=p.min_price,
            max_price=p.max_price,
            target_size_val=p.target_size_value,
            target_size_unit=p.target_size_unit,
        )


class ThelawalaSearchEngine(SearchEngine):
    """File-path constructor wrapper around SearchEngine for app/batch callers."""

    def __init__(
        self,
        catalog_path: str | Path = "data/catalog.csv",
        inventory_path: str | Path = "data/inventory.csv",
        log_path: str | Path | None = "data/search_log.jsonl",
    ) -> None:
        catalog_df = load_catalog_data(catalog_path, inventory_path)
        signals: SearchLogSignals | None = None
        if log_path is not None and Path(log_path).exists():
            valid_skus = set(catalog_df["sku_id"])
            signals = load_search_log_signals(log_path, valid_skus=valid_skus)
        super().__init__(catalog_df=catalog_df, log_signals=signals)
