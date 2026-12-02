"""Thelawala Grocery Search backend package."""

from thelawala_search.batch import run_batch
from thelawala_search.data_loader import load_catalog_data, normalize_text, parse_size
from thelawala_search.engine import (
    EvaluationReport,
    GoldenQueryCase,
    QueryEvaluation,
    RetrievalMode,
    SearchEngine,
    SearchResult,
    evaluate_search,
)
from thelawala_search.image_mapper import (
    ImageMapper,
    ProductImageRecord,
    ResolvedProductImage,
    load_image_mapper,
)
from thelawala_search.log_signals import (
    SearchLogSignals,
    SearchLogSummary,
    load_search_log_signals,
    summarize_search_log,
)
from thelawala_search.query_parser import ParsedQuery, parse_query

__all__ = [
    "EvaluationReport",
    "GoldenQueryCase",
    "ImageMapper",
    "ParsedQuery",
    "ProductImageRecord",
    "QueryEvaluation",
    "ResolvedProductImage",
    "RetrievalMode",
    "SearchEngine",
    "SearchLogSignals",
    "SearchLogSummary",
    "SearchResult",
    "evaluate_search",
    "load_catalog_data",
    "load_image_mapper",
    "load_search_log_signals",
    "normalize_text",
    "parse_query",
    "parse_size",
    "run_batch",
    "summarize_search_log",
]
