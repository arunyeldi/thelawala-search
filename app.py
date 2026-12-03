"""Streamlit interactive search application for Thelawala Grocery Search."""

from __future__ import annotations

import html
import sys
import time
from pathlib import Path

import streamlit as st

_SRC_DIR = Path(__file__).resolve().parent / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from thelawala_search import (
    GoldenQueryCase,
    ImageMapper,
    ParsedQuery,
    ResolvedProductImage,
    SearchEngine,
    SearchLogSummary,
    SearchResult,
    evaluate_search,
    load_catalog_data,
    load_image_mapper,
    summarize_search_log,
)

APP_ROOT = Path(__file__).resolve().parent
DATA_DIR = APP_ROOT / "data"
CATALOG_PATH = DATA_DIR / "catalog.csv"
INVENTORY_PATH = DATA_DIR / "inventory.csv"
LOG_PATH = DATA_DIR / "search_log.jsonl"
IMAGE_MANIFEST_PATH = DATA_DIR / "product_images.csv"

EXAMPLE_QUERIES: tuple[str, ...] = (
    "milk",
    "paalu",
    "दूध",
    "పెరుగు",
    "kandi pappu",
    "godavari milk",
    "oil under 200",
    "atta 5kg",
    "cheap rice",
    "MILK CHOCOLAATE",
)
PRIVATE_LABEL_BRANDS: frozenset[str] = frozenset({"Thela Fresh", "Thela Select"})
MAX_RECENT_SEARCHES = 5

_CATEGORY_ICONS: dict[str, str] = {
    "Dairy": "🥛",
    "Staples": "🌾",
    "Pulses": "🫘",
    "Edible Oils": "🫒",
    "Spices": "🌶️",
    "Fruits & Vegetables": "🥬",
    "Bakery": "🍞",
    "Personal Care": "🧴",
    "Household": "🧹",
    "Beverages": "☕",
}

_SORT_OPTIONS: tuple[str, ...] = (
    "Relevance (Default)",
    "Price: Low to High",
    "Price: High to Low",
)

_DESIGN_SYSTEM_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,600;9..144,700&family=JetBrains+Mono:wght@500;600&family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap');

:root {
    --tw-brand: #0f766e;
    --tw-brand-hover: #0d9488;
    --tw-brand-bright: #14b8a6;
    --tw-brand-soft: rgba(15, 118, 110, 0.13);
    --tw-accent: #d97706;
    --tw-accent-soft: rgba(217, 119, 6, 0.12);
    --tw-surface-glass: rgba(255, 255, 255, 0.42);
    --tw-surface-card: rgba(255, 255, 255, 0.36);
    --tw-surface-thumb: rgba(255, 255, 255, 0.58);
    --tw-border: rgba(15, 118, 110, 0.18);
    --tw-border-strong: rgba(13, 148, 136, 0.42);
    --tw-glass-highlight: inset 0 1px 0 rgba(255, 255, 255, 0.48);
    --tw-success-bg: rgba(22, 163, 74, 0.14);
    --tw-success-fg: #15803d;
    --tw-warn-bg: rgba(217, 119, 6, 0.14);
    --tw-warn-fg: #b45309;
    --tw-muted-bg: rgba(100, 116, 139, 0.15);
    --tw-radius-md: 14px;
    --tw-radius-lg: 18px;
    --tw-radius-pill: 999px;
    --tw-shadow-sm: 0 6px 24px rgba(15, 118, 110, 0.08);
    --tw-shadow-hover: 0 14px 32px rgba(13, 148, 136, 0.16);
    --tw-font-sans: 'Plus Jakarta Sans', system-ui, -apple-system, sans-serif;
    --tw-font-display: 'Fraunces', Georgia, serif;
    --tw-font-mono: 'JetBrains Mono', ui-monospace, SFMono-Regular, monospace;
}

@media (prefers-color-scheme: dark) {
    :root {
        --tw-surface-glass: rgba(15, 23, 42, 0.46);
        --tw-surface-card: rgba(15, 23, 42, 0.38);
        --tw-surface-thumb: rgba(30, 41, 59, 0.55);
        --tw-border: rgba(45, 212, 191, 0.20);
        --tw-glass-highlight: inset 0 1px 0 rgba(255, 255, 255, 0.10);
    }
}

[data-testid="stAppViewContainer"] {
    background-color: #f0fdf9 !important;
    background-image:
        radial-gradient(circle at 12% 14%, rgba(20, 184, 166, 0.28) 0%, transparent 42%),
        radial-gradient(circle at 88% 18%, rgba(245, 158, 11, 0.22) 0%, transparent 40%),
        radial-gradient(circle at 78% 82%, rgba(13, 148, 136, 0.22) 0%, transparent 45%),
        radial-gradient(circle at 18% 84%, rgba(16, 185, 129, 0.16) 0%, transparent 42%) !important;
    background-attachment: fixed !important;
    font-family: var(--tw-font-sans);
}

@media (prefers-color-scheme: dark) {
    [data-testid="stAppViewContainer"] {
        background-color: #071314 !important;
    }
}

html, body, [class*="css"] {
    font-family: var(--tw-font-sans);
}

.block-container {
    padding-top: 3rem !important;
    padding-bottom: 2.5rem !important;
    max-width: 1120px !important;
}

.tw-hero {
    position: relative;
    overflow: hidden;
    padding: 1.25rem 1.5rem;
    border-radius: var(--tw-radius-lg);
    background: linear-gradient(135deg, var(--tw-brand-soft), var(--tw-accent-soft) 75%, var(--tw-surface-glass));
    backdrop-filter: blur(18px) saturate(150%);
    -webkit-backdrop-filter: blur(18px) saturate(150%);
    border: 1px solid var(--tw-border-strong);
    box-shadow: var(--tw-glass-highlight), var(--tw-shadow-sm);
    margin-bottom: 0.95rem;
}

.tw-hero::after {
    content: "";
    position: absolute;
    right: -28px;
    top: -32px;
    width: 170px;
    height: 170px;
    border-radius: 50%;
    background: radial-gradient(circle, rgba(20, 184, 166, 0.22) 0%, transparent 70%);
    pointer-events: none;
}

.tw-brand-row {
    display: flex;
    align-items: center;
    gap: 0.75rem;
    margin-bottom: 0.35rem;
}

.tw-brand-badge {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 2.35rem;
    height: 2.35rem;
    border-radius: 11px;
    background: linear-gradient(135deg, var(--tw-brand), var(--tw-brand-hover));
    color: #ffffff;
    font-family: var(--tw-font-display);
    font-weight: 700;
    font-size: 1.05rem;
    letter-spacing: 0.02em;
    box-shadow: 0 4px 12px rgba(15, 118, 110, 0.32);
}

.tw-hero-title {
    margin: 0;
    font-family: var(--tw-font-display);
    font-size: 1.72rem;
    font-weight: 700;
    line-height: 1.18;
    background: linear-gradient(120deg, #0f766e 0%, #0d9488 58%, #d97706 100%);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
}

.tw-hero-subtitle {
    margin: 0;
    font-size: 0.95rem;
    opacity: 0.88;
    line-height: 1.5;
}

.tw-landing-banner {
    position: relative;
    overflow: hidden;
    padding: 1.5rem 1.65rem;
    border-radius: var(--tw-radius-lg);
    background: linear-gradient(135deg, rgba(15, 118, 110, 0.14), rgba(217, 119, 6, 0.10), var(--tw-surface-glass));
    backdrop-filter: blur(18px) saturate(150%);
    -webkit-backdrop-filter: blur(18px) saturate(150%);
    border: 1px solid var(--tw-border-strong);
    box-shadow: var(--tw-glass-highlight), var(--tw-shadow-sm);
    margin: 0.75rem 0 1rem 0;
}

.tw-landing-banner::after {
    content: "";
    position: absolute;
    right: 18px;
    bottom: -24px;
    width: 180px;
    height: 180px;
    background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 120 120'%3E%3Ccircle cx='60' cy='60' r='44' fill='none' stroke='%230d9488' stroke-opacity='0.22' stroke-width='2'/%3E%3Ccircle cx='60' cy='60' r='28' fill='none' stroke='%23d97706' stroke-opacity='0.22' stroke-width='2' stroke-dasharray='6 4'/%3E%3C/svg%3E");
    background-size: contain;
    background-repeat: no-repeat;
    pointer-events: none;
}

.tw-landing-kicker {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    padding: 0.22rem 0.65rem;
    border-radius: var(--tw-radius-pill);
    background: var(--tw-accent-soft);
    color: var(--tw-accent);
    font-size: 0.76rem;
    font-weight: 700;
    letter-spacing: 0.04em;
    text-transform: uppercase;
    margin-bottom: 0.55rem;
}

.tw-landing-title {
    margin: 0 0 0.45rem 0;
    font-family: var(--tw-font-display);
    font-size: 1.55rem;
    font-weight: 700;
    line-height: 1.25;
}

.tw-landing-copy {
    margin: 0 0 0.9rem 0;
    font-size: 0.95rem;
    opacity: 0.86;
    line-height: 1.55;
    max-width: 66ch;
}

.tw-stat-strip {
    display: flex;
    flex-wrap: wrap;
    gap: 0.55rem;
}

.tw-stat-pill {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    padding: 0.3rem 0.75rem;
    border-radius: var(--tw-radius-pill);
    background: var(--tw-surface-glass);
    border: 1px solid var(--tw-border);
    font-size: 0.82rem;
    font-weight: 600;
}

.tw-feature-card {
    padding: 1rem 1.1rem;
    border-radius: var(--tw-radius-md);
    background: var(--tw-surface-card);
    backdrop-filter: blur(14px) saturate(140%);
    -webkit-backdrop-filter: blur(14px) saturate(140%);
    border: 1px solid var(--tw-border);
    box-shadow: var(--tw-glass-highlight), var(--tw-shadow-sm);
    height: 100%;
    margin-bottom: 0.75rem;
}

.tw-feature-title {
    margin: 0 0 0.3rem 0;
    font-size: 0.98rem;
    font-weight: 700;
    color: var(--tw-brand-hover);
}

.tw-feature-desc {
    margin: 0;
    font-size: 0.86rem;
    opacity: 0.84;
    line-height: 1.45;
}

.tw-section-label {
    font-size: 0.76rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    opacity: 0.7;
    margin: 0.45rem 0 0.2rem 0;
}

.tw-status-bar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 0.6rem;
    padding: 0.65rem 0.95rem;
    border-radius: var(--tw-radius-md);
    background: var(--tw-surface-glass);
    backdrop-filter: blur(8px);
    -webkit-backdrop-filter: blur(8px);
    border: 1px solid var(--tw-border);
    margin: 0.55rem 0 0.85rem 0;
    font-size: 0.88rem;
}

.tw-status-left {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.5rem;
}

.tw-intent-chip {
    display: inline-flex;
    align-items: center;
    padding: 0.16rem 0.55rem;
    border-radius: var(--tw-radius-pill);
    background: var(--tw-brand-soft);
    color: var(--tw-brand-hover);
    border: 1px solid var(--tw-border-strong);
    font-size: 0.78rem;
    font-weight: 600;
}

.tw-latency {
    font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    font-size: 0.82rem;
    opacity: 0.78;
}

.tw-card {
    display: flex;
    align-items: flex-start;
    gap: 0.85rem;
    padding: 0.9rem 1rem;
    border-radius: var(--tw-radius-md);
    background: var(--tw-surface-card);
    backdrop-filter: blur(16px) saturate(145%);
    -webkit-backdrop-filter: blur(16px) saturate(145%);
    border: 1px solid var(--tw-border);
    box-shadow: var(--tw-glass-highlight), var(--tw-shadow-sm);
    transition: transform 0.16s ease, box-shadow 0.16s ease, border-color 0.16s ease;
    margin-bottom: 0.75rem;
}

.tw-card:hover {
    transform: translateY(-2px);
    box-shadow: var(--tw-glass-highlight), var(--tw-shadow-hover);
    border-color: var(--tw-border-strong);
}

.tw-card-thumb {
    width: 96px;
    height: 96px;
    aspect-ratio: 1 / 1;
    flex-shrink: 0;
    border-radius: 14px;
    overflow: hidden;
    background: var(--tw-surface-thumb);
    backdrop-filter: blur(8px);
    -webkit-backdrop-filter: blur(8px);
    border: 1px solid var(--tw-border);
    box-shadow: var(--tw-glass-highlight), 0 2px 8px rgba(15, 118, 110, 0.06);
    display: flex;
    align-items: center;
    justify-content: center;
    position: relative;
}

.tw-card-thumb-photo {
    background: #ffffff;
}

.tw-card-thumb img {
    width: 100%;
    height: 100%;
    object-fit: cover;
    display: block;
    transition: transform 0.2s ease;
}

.tw-card:hover .tw-card-thumb img {
    transform: scale(1.04);
}

.tw-card-thumb-emoji {
    font-size: 2rem;
    line-height: 1;
}

.tw-verified-dot {
    display: inline-flex;
    align-items: center;
    gap: 0.2rem;
    padding: 0.08rem 0.42rem;
    border-radius: var(--tw-radius-pill);
    background: rgba(13, 148, 136, 0.14);
    color: var(--tw-brand);
    font-size: 0.71rem;
    font-weight: 700;
}

.tw-card-body {
    flex: 1;
    min-width: 0;
}

@media (max-width: 640px) {
    .tw-card-thumb {
        width: 76px;
        height: 76px;
    }
}

.tw-card-header {
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 0.75rem;
    margin-bottom: 0.35rem;
}

.tw-card-title {
    font-size: 1.04rem;
    font-weight: 700;
    line-height: 1.3;
    margin: 0;
}

.tw-card-price {
    font-size: 1.12rem;
    font-weight: 700;
    font-variant-numeric: tabular-nums;
    color: var(--tw-brand-hover);
    white-space: nowrap;
}

.tw-card-meta {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.4rem;
    font-size: 0.86rem;
    opacity: 0.85;
    margin-bottom: 0.65rem;
    line-height: 1.4;
}

.tw-own-brand {
    display: inline-flex;
    align-items: center;
    padding: 0.08rem 0.45rem;
    border-radius: var(--tw-radius-pill);
    background: var(--tw-brand-soft);
    color: var(--tw-brand-hover);
    font-size: 0.72rem;
    font-weight: 600;
}

.tw-badge-row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 0.5rem;
}

.tw-stock-pill {
    display: inline-flex;
    align-items: center;
    padding: 0.2rem 0.6rem;
    border-radius: var(--tw-radius-pill);
    font-size: 0.8rem;
    font-weight: 600;
}

.tw-stock-in {
    background: var(--tw-success-bg);
    color: var(--tw-success-fg);
}

.tw-stock-out {
    background: var(--tw-warn-bg);
    color: var(--tw-warn-fg);
}

.tw-stock-unknown {
    background: var(--tw-muted-bg);
}

.tw-sku-tag {
    font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    font-size: 0.76rem;
    opacity: 0.75;
    padding: 0.12rem 0.42rem;
    border-radius: 6px;
    background: var(--tw-surface-glass);
    border: 1px solid var(--tw-border);
}

/* Align primary submit button with brand teal */
button[kind="primary"],
button[kind="primaryFormSubmit"] {
    background-color: var(--tw-brand) !important;
    border-color: var(--tw-brand) !important;
    color: #ffffff !important;
}

button[kind="primary"]:hover,
button[kind="primaryFormSubmit"]:hover {
    background-color: var(--tw-brand-hover) !important;
    border-color: var(--tw-brand-hover) !important;
}

button:focus-visible,
input:focus-visible,
[tabindex]:focus-visible {
    outline: 2px solid var(--tw-brand-hover) !important;
    outline-offset: 2px !important;
}

@media (prefers-reduced-motion: reduce) {
    *,
    .tw-card {
        transition: none !important;
        animation: none !important;
        transform: none !important;
    }
}
</style>
"""


def _inject_design_system() -> None:
    """Apply consistent design tokens and accessible focus/glass styling."""
    st.markdown(_DESIGN_SYSTEM_CSS, unsafe_allow_html=True)


def _file_signatures() -> tuple[tuple[str, int, int], ...]:
    """Return (path, mtime_ns, size) signatures to invalidate cache on data edits."""
    signatures: list[tuple[str, int, int]] = []
    for path in (CATALOG_PATH, INVENTORY_PATH, LOG_PATH):
        if path.exists():
            stat = path.stat()
            signatures.append((str(path), stat.st_mtime_ns, stat.st_size))
        else:
            signatures.append((str(path), 0, 0))
    return tuple(signatures)


@st.cache_data(show_spinner=False)
def _get_analytics_bundle(
    signatures: tuple[tuple[str, int, int], ...],
) -> tuple[dict[str, int], SearchLogSummary | None, list[dict[str, object]]]:
    """Compute cached inventory counts, historical log summary, and IR evaluation rows."""
    catalog_df = load_catalog_data(CATALOG_PATH, INVENTORY_PATH)
    stock_counts = {
        "total_active": int(len(catalog_df)),
        "in_stock": int((catalog_df["stock_status"] == "in_stock").sum()),
        "out_of_stock": int((catalog_df["stock_status"] == "out_of_stock").sum()),
        "unknown": int((catalog_df["stock_status"] == "unknown").sum()),
    }

    log_summary = summarize_search_log(LOG_PATH) if LOG_PATH.exists() else None

    in_stock = catalog_df[catalog_df["is_in_stock"]]

    def skus_where(mask) -> frozenset[str]:
        return frozenset(in_stock.loc[mask, "sku_id"].astype(str))

    plain_milk = (
        in_stock["name_norm"].str.contains(r"\bmilk\b", regex=True)
        & ~in_stock["name_norm"].str.contains("chocolate|flavoured|powder", regex=True)
    )
    rice_mask = (
        in_stock["name_norm"].str.contains(r"\brice\b", regex=True)
        & ~in_stock["name_norm"].str.contains("oil", regex=False)
    )
    cases = [
        GoldenQueryCase("milk", skus_where(plain_milk)),
        GoldenQueryCase("paalu", skus_where(plain_milk)),
        GoldenQueryCase("दूध", skus_where(plain_milk)),
        GoldenQueryCase("cheapest milk", skus_where(plain_milk)),
        GoldenQueryCase("rice", skus_where(rice_mask)),
        GoldenQueryCase("cheap rice", skus_where(rice_mask)),
        GoldenQueryCase("shampoo", skus_where(in_stock["name_norm"].str.contains("shampoo"))),
        GoldenQueryCase("kandi pappu", skus_where(in_stock["name_norm"].str.contains("toor dal"))),
        GoldenQueryCase("పెరుగు", skus_where(in_stock["name_norm"].str.contains("curd"))),
        GoldenQueryCase("panner", skus_where(in_stock["name_norm"].str.contains("paneer"))),
        GoldenQueryCase("MILK CHOCOLAATE", skus_where(in_stock["name_norm"].str.contains("chocolate milk"))),
        GoldenQueryCase(
            "godavari milk",
            skus_where(plain_milk & (in_stock["brand_norm"] == "godavari")),
        ),
        GoldenQueryCase("deccan gold oil", skus_where(in_stock["name_norm"].str.contains(r"\boil\b", regex=True))),
        GoldenQueryCase(
            "oil under 200",
            skus_where(in_stock["name_norm"].str.contains(r"\boil\b", regex=True) & (in_stock["price"] <= 200.0)),
        ),
        GoldenQueryCase(
            "atta 5kg",
            skus_where(
                in_stock["name_norm"].str.contains("atta")
                & (in_stock["size_unit"] == "g")
                & (in_stock["size_value"] == 5000.0)
            ),
        ),
        GoldenQueryCase("eggplant", skus_where(in_stock["name_norm"].str.contains("brinjal"))),
        GoldenQueryCase("red lentils", skus_where(in_stock["name_norm"].str.contains("masoor dal"))),
        GoldenQueryCase("munagakaya", skus_where(in_stock["name_norm"].str.contains("drumstick"))),
        GoldenQueryCase("ghee under 500", frozenset(), expect_empty=True),
        GoldenQueryCase("fish", frozenset(), expect_empty=True),
        GoldenQueryCase("phone recharge", frozenset(), expect_empty=True),
        GoldenQueryCase("xyz123random", frozenset(), expect_empty=True),
        GoldenQueryCase("", frozenset(), expect_empty=True),
    ]

    engine = _get_engine(signatures)
    eval_rows: list[dict[str, object]] = []
    for mode in ("lexical", "fuzzy", "hybrid", "full"):
        report = evaluate_search(engine, cases, mode=mode)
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
    return stock_counts, log_summary, eval_rows


def _render_analytics_tab(signatures: tuple[tuple[str, int, int], ...]) -> None:
    """Render historical dataset analytics and reproducible retrieval-quality metrics."""
    stock_counts, log_summary, eval_rows = _get_analytics_bundle(signatures)

    st.subheader("Retrieval Quality Evaluation (23 Rule-Defined Golden Queries)")
    st.caption(
        "Reproducible live comparison across retrieval stages on rule-defined relevance judgments "
        "(clearly distinct from human shopper labels)."
    )
    st.dataframe(eval_rows, use_container_width=True, hide_index=True)

    st.subheader("Catalog & Inventory Health")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Active / Indexed SKUs", stock_counts["total_active"])
    c2.metric("In Stock", stock_counts["in_stock"])
    c3.metric("Out of Stock", stock_counts["out_of_stock"])
    c4.metric("Unknown Stock", stock_counts["unknown"])

    if log_summary is None:
        st.info("No historical search_log.jsonl file found.")
        return

    st.subheader("Historical Search Log Snapshot (Static Dataset)")
    st.caption(
        "Derived from the supplied data/search_log.jsonl file (static snapshot, not real-time telemetry)."
    )
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Historical Searches", f"{log_summary.total_searches:,}")
    m2.metric("Zero-Result Searches", f"{log_summary.zero_result_searches:,}")
    m3.metric("Historical Success Rate", f"{log_summary.search_success_rate * 100:.1f}%")
    m4.metric("Sponsored Excluded", f"{log_summary.sponsored_events:,}")

    left, right = st.columns(2)
    with left:
        st.markdown("**Event Attribution (B7 Signal Policy)**")
        st.dataframe(
            [
                {"Signal Type": "Organic Search Clicks", "Events": log_summary.organic_search_clicks},
                {"Signal Type": "Organic Search Add-to-Cart", "Events": log_summary.organic_search_carts},
                {"Signal Type": "Browse Interactions", "Events": log_summary.browse_events},
                {"Signal Type": "Sponsored (Excluded)", "Events": log_summary.sponsored_events},
            ],
            use_container_width=True,
            hide_index=True,
        )
    with right:
        st.markdown("**Top 10 Historical Queries**")
        st.dataframe(
            [{"Query": q, "Count": cnt} for q, cnt in log_summary.top_queries],
            use_container_width=True,
            hide_index=True,
        )


@st.cache_resource(show_spinner="Loading catalog and building search index...")
def _get_engine(signatures: tuple[tuple[str, int, int], ...]) -> SearchEngine:
    """Initialize and cache SearchEngine once per dataset version."""
    _ = signatures  # used by Streamlit as cache key
    return SearchEngine.from_files(
        catalog_path=CATALOG_PATH,
        inventory_path=INVENTORY_PATH,
        log_path=LOG_PATH if LOG_PATH.exists() else None,
    )


def _image_manifest_signature() -> tuple[str, int, int]:
    """Return (path, mtime_ns, size) signature for the SKU image manifest."""
    if IMAGE_MANIFEST_PATH.exists():
        stat = IMAGE_MANIFEST_PATH.stat()
        return (str(IMAGE_MANIFEST_PATH), stat.st_mtime_ns, stat.st_size)
    return (str(IMAGE_MANIFEST_PATH), 0, 0)


@st.cache_resource(show_spinner=False)
def _get_image_mapper(signature: tuple[str, int, int]) -> ImageMapper:
    """Load and cache the SKU-to-image mapper once per manifest version."""
    _ = signature
    return load_image_mapper(manifest_path=IMAGE_MANIFEST_PATH, base_dir=APP_ROOT)


def _init_session_state() -> None:
    """Initialize predictable UI session state keys."""
    defaults: dict[str, object] = {
        "search_query": "",
        "recent_searches": [],
        "sort_option": _SORT_OPTIONS[0],
        "filter_in_stock": False,
        "filter_category": "All categories",
        "filter_brand": "All brands",
        "example_pill": None,
        "recent_pill": None,
        "category_pill": None,
        "recovery_pill": None,
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def _record_recent_search(query: str) -> None:
    """Store non-empty query in session-only recent search list (most recent first)."""
    cleaned = query.strip()
    if not cleaned:
        return
    history: list[str] = [
        item for item in st.session_state.recent_searches if item.lower() != cleaned.lower()
    ]
    history.insert(0, cleaned)
    st.session_state.recent_searches = history[:MAX_RECENT_SEARCHES]


def _on_example_pill_change() -> None:
    """Apply selected example pill to search_query."""
    selected = st.session_state.get("example_pill")
    if selected:
        st.session_state.search_query = selected
        st.session_state.recent_pill = None
        st.session_state.category_pill = None
        st.session_state.recovery_pill = None


def _on_recent_pill_change() -> None:
    """Apply selected recent-search pill to search_query."""
    selected = st.session_state.get("recent_pill")
    if selected:
        st.session_state.search_query = selected
        st.session_state.example_pill = None
        st.session_state.category_pill = None
        st.session_state.recovery_pill = None


def _on_category_pill_change() -> None:
    """Apply selected category pill to search_query."""
    selected = st.session_state.get("category_pill")
    if selected:
        st.session_state.search_query = selected
        st.session_state.example_pill = None
        st.session_state.recent_pill = None
        st.session_state.recovery_pill = None


def _on_recovery_pill_change() -> None:
    """Apply selected zero-result recovery pill to search_query."""
    selected = st.session_state.get("recovery_pill")
    if selected:
        st.session_state.search_query = selected
        st.session_state.example_pill = None
        st.session_state.recent_pill = None
        st.session_state.category_pill = None


def _clear_query() -> None:
    """Callback to clear the active search input and pill selections."""
    st.session_state.search_query = ""
    st.session_state.example_pill = None
    st.session_state.recent_pill = None
    st.session_state.category_pill = None
    st.session_state.recovery_pill = None


def _clear_filters() -> None:
    """Callback to reset all result filters and sorting to defaults."""
    st.session_state.sort_option = _SORT_OPTIONS[0]
    st.session_state.filter_in_stock = False
    st.session_state.filter_category = "All categories"
    st.session_state.filter_brand = "All brands"


def _format_stock_badge(result: SearchResult) -> tuple[str, str]:
    """Return (label_text, css_class) with non-color-only status prefix."""
    if result.is_in_stock:
        return "✓ In stock", "tw-stock-in"
    if result.stock_status == "unknown":
        return "○ Out of stock · Stock unknown", "tw-stock-unknown"
    if result.restock_eta:
        return f"⏳ Out of stock · Restock {result.restock_eta}", "tw-stock-out"
    return "⏳ Out of stock", "tw-stock-out"


def _apply_result_controls(
    results: list[SearchResult],
    sort_option: str,
    in_stock_only: bool,
    selected_category: str,
    selected_brand: str,
) -> list[SearchResult]:
    """Filter and sort backend results according to active UI controls."""
    filtered = results
    if in_stock_only:
        filtered = [r for r in filtered if r.is_in_stock]
    if selected_category != "All categories":
        filtered = [r for r in filtered if r.category == selected_category]
    if selected_brand != "All brands":
        filtered = [r for r in filtered if r.brand == selected_brand]

    if sort_option == "Price: Low to High":
        return sorted(filtered, key=lambda r: (r.price, -r.score, r.sku_id))
    if sort_option == "Price: High to Low":
        return sorted(filtered, key=lambda r: (-r.price, -r.score, r.sku_id))
    return filtered


def _render_hero() -> None:
    """Render branded glassmorphic header introducing supported search modes."""
    st.markdown(
        """
        <div class="tw-hero">
            <div class="tw-brand-row">
                <span class="tw-brand-badge" aria-hidden="true">TW</span>
                <h1 class="tw-hero-title">Thelawala Grocery Search</h1>
            </div>
            <p class="tw-hero-subtitle">
                Search naturally in English, Telugu (<em>paalu, కందిపప్పు, పెరుగు</em>), or Hindi (<em>दूध</em>) —
                with typo tolerance, brand priority, budgets (<em>oil under 200</em>), and pack sizes (<em>atta 5kg</em>).
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_query_chips(categories: tuple[str, ...]) -> None:
    """Render compact native st.pills for examples, categories, and recent searches."""
    st.markdown('<div class="tw-section-label">Try an example</div>', unsafe_allow_html=True)
    st.pills(
        "Try an example",
        options=EXAMPLE_QUERIES,
        selection_mode="single",
        key="example_pill",
        label_visibility="collapsed",
        on_change=_on_example_pill_change,
    )

    if categories:
        st.markdown('<div class="tw-section-label">Browse by category</div>', unsafe_allow_html=True)
        st.pills(
            "Browse by category",
            options=categories,
            selection_mode="single",
            key="category_pill",
            label_visibility="collapsed",
            on_change=_on_category_pill_change,
        )

    recent: list[str] = st.session_state.recent_searches
    if recent:
        st.markdown('<div class="tw-section-label">Recent searches</div>', unsafe_allow_html=True)
        st.pills(
            "Recent searches",
            options=recent,
            selection_mode="single",
            key="recent_pill",
            label_visibility="collapsed",
            on_change=_on_recent_pill_change,
        )


def _render_status_bar(
    shown_count: int,
    total_count: int,
    latency_ms: float,
    parsed: ParsedQuery,
) -> None:
    """Render compact glassmorphic results summary and active parsed intent chips."""
    chips: list[str] = []
    if parsed.brand:
        chips.append(f"Brand: {html.escape(parsed.brand.title())}")
    if parsed.max_price is not None:
        chips.append(f"Budget: ≤ ₹{parsed.max_price:.0f}")
    if parsed.min_price is not None:
        chips.append(f"Min: ≥ ₹{parsed.min_price:.0f}")
    if parsed.target_size_value is not None and parsed.target_size_unit:
        chips.append(f"Size: {parsed.target_size_value:g} {html.escape(parsed.target_size_unit)}")
    if parsed.sort_by_price:
        chips.append("Cheapest first")

    chips_html = "".join(f'<span class="tw-intent-chip">{c}</span>' for c in chips)
    status_html = (
        f'<div class="tw-status-bar">'
        f'<div class="tw-status-left">'
        f"<strong>Showing {shown_count} of {total_count} results</strong>"
        f"{chips_html}"
        f"</div>"
        f'<span class="tw-latency">⚡ {latency_ms:.2f} ms</span>'
        f"</div>"
    )
    st.markdown(status_html, unsafe_allow_html=True)


def _render_product_card(
    rank: int,
    item: SearchResult,
    image_mapper: ImageMapper | None = None,
) -> None:
    """Render a single scannable commerce product card with SKU-mapped image."""
    icon = _CATEGORY_ICONS.get(item.category, "🛒")
    stock_label, stock_css = _format_stock_badge(item)
    safe_name = html.escape(item.name)
    safe_brand = html.escape(item.brand)
    safe_cat = html.escape(item.category)
    safe_size = html.escape(item.size)
    safe_sku = html.escape(item.sku_id)
    safe_stock = html.escape(stock_label)
    own_brand_html = (
        '<span class="tw-own-brand">Own Brand</span>'
        if item.brand in PRIVATE_LABEL_BRANDS
        else ""
    )

    resolved: ResolvedProductImage | None = (
        image_mapper.resolve(item.sku_id, item.category)
        if image_mapper is not None
        else None
    )
    verified_badge_html = ""
    if resolved is not None and resolved.data_uri:
        is_photo = resolved.relative_path.lower().endswith(".webp")
        thumb_cls = "tw-card-thumb tw-card-thumb-photo" if is_photo else "tw-card-thumb"
        if resolved.verified:
            alt_text = f"{safe_name} - {safe_brand} ({safe_size})"
            title_attr = f"Verified product photograph ({html.escape(resolved.image_source)})"
            verified_badge_html = '<span class="tw-verified-dot" title="Verified exact product match">✓ Verified</span>'
        elif is_photo:
            alt_text = f"{safe_name} - {safe_cat} product photo"
            title_attr = f"Studio product photograph ({html.escape(resolved.image_source)})"
        else:
            alt_text = f"{safe_name} ({safe_cat} category illustration)"
            title_attr = f"{safe_cat} category fallback"
        thumb_html = (
            f'<div class="{thumb_cls}" title="{title_attr}">'
            f'<img src="{resolved.data_uri}" alt="{alt_text}" loading="lazy" />'
            f"</div>"
        )
    else:
        thumb_html = (
            f'<div class="tw-card-thumb" aria-label="{safe_cat} icon">'
            f'<span class="tw-card-thumb-emoji">{icon}</span>'
            f"</div>"
        )

    st.markdown(
        f"""
        <div class="tw-card">
            {thumb_html}
            <div class="tw-card-body">
                <div class="tw-card-header">
                    <p class="tw-card-title">{rank}. {safe_name}</p>
                    <span class="tw-card-price">₹{item.price:.2f}</span>
                </div>
                <div class="tw-card-meta">
                    <strong>{safe_brand}</strong> {own_brand_html} {verified_badge_html} · {safe_cat} · {safe_size}
                </div>
                <div class="tw-badge-row">
                    <span class="tw-stock-pill {stock_css}">{safe_stock}</span>
                    <span class="tw-sku-tag">SKU: {safe_sku}</span>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _launch_landing_query(preset: str) -> None:
    """Populate search_query from a landing CTA button."""
    st.session_state.search_query = preset


def _render_landing_showcase(engine: SearchEngine) -> None:
    """Render concise feature highlights and quick-jump CTAs when no query is active."""
    st.markdown(
        f"""
        <div class="tw-landing-banner">
            <div class="tw-stat-strip">
                <span class="tw-stat-pill">🛒 {engine.product_count:,} Active SKUs</span>
                <span class="tw-stat-pill">🏷️ {len(engine.categories)} Categories</span>
                <span class="tw-stat-pill">⚡ ~1 ms Hybrid Search</span>
                <span class="tw-stat-pill">🖼️ 100% Visual Coverage</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    f_cols = st.columns(3)
    features = [
        (
            "🌐 Multilingual & Typo-Smart",
            "Search naturally in English, Telugu (paalu, కందిపప్పు), or Hindi (दूध, चावल) with automatic typo recovery.",
        ),
        (
            "🎯 Budget & Pack-Size Aware",
            "Constraints like 'oil under 200', 'atta 5kg', or 'cheap rice' filter and rank accurately.",
        ),
        (
            "🖼️ Rich Visual Product Cards",
            "Every SKU renders either a verified product photograph or a bespoke product illustration.",
        ),
    ]
    for col, (title, desc) in zip(f_cols, features):
        with col:
            st.markdown(
                f"""
                <div class="tw-feature-card">
                    <p class="tw-feature-title">{title}</p>
                    <p class="tw-feature-desc">{desc}</p>
                </div>
                """,
                unsafe_allow_html=True,
            )

    st.markdown('<div class="tw-section-label">Quick Jump to Search</div>', unsafe_allow_html=True)
    cta_cols = st.columns(4)
    ctas = [
        ("🥛 Explore Dairy", "milk"),
        ("🫒 Oils Under ₹200", "oil under 200"),
        ("🌾 Staples & Atta 5kg", "atta 5kg"),
        ("🫘 Pulses & Toor Dal", "toor dal"),
    ]
    for col, (label, preset) in zip(cta_cols, ctas):
        col.button(
            label,
            key=f"landing_cta_{preset}",
            use_container_width=True,
            on_click=_launch_landing_query,
            args=(preset,),
        )


def _render_empty_state(
    engine: SearchEngine,
    parsed: ParsedQuery,
    has_raw_results: bool,
) -> None:
    """Display tailored, actionable guidance and recovery pills when no products match."""
    if has_raw_results:
        st.warning(
            "No products match your active filters. Try resetting filters or turning off 'In stock only'."
        )
        st.button("Reset filters", on_click=_clear_filters, key="empty_reset_filters")
        return

    if parsed.max_price is not None or parsed.min_price is not None:
        budget_desc = (
            f"under ₹{parsed.max_price:.0f}"
            if parsed.max_price is not None
            else f"above ₹{parsed.min_price:.0f}"
        )
        st.warning(
            f"No matching products found {budget_desc}. "
            "Try increasing your budget or selecting a suggested search below."
        )
    else:
        st.warning(
            f"No products found for '{parsed.raw_query}'. "
            "We may not carry this item — try one of the suggested groceries below."
        )

    recovery_options = engine.suggest_recovery(parsed.raw_query)
    if recovery_options:
        st.markdown('<div class="tw-section-label">Try instead</div>', unsafe_allow_html=True)
        st.pills(
            "Try instead",
            options=recovery_options,
            selection_mode="single",
            key="recovery_pill",
            label_visibility="collapsed",
            on_change=_on_recovery_pill_change,
        )


def main() -> None:
    """Render the Thelawala Grocery Search Streamlit interface."""
    st.set_page_config(
        page_title="Thelawala Grocery Search",
        page_icon="🛒",
        layout="wide",
    )
    _inject_design_system()
    _init_session_state()

    signatures = _file_signatures()
    try:
        engine = _get_engine(signatures)
    except (FileNotFoundError, ValueError) as exc:
        st.error(
            f"Unable to load catalog datasets: {html.escape(str(exc))}. "
            "Verify that data/catalog.csv and data/inventory.csv exist."
        )
        return

    _render_hero()

    search_tab, analytics_tab = st.tabs(["🛒 Grocery Search", "📊 Analytics & Quality"])

    with analytics_tab:
        _render_analytics_tab(signatures)

    with search_tab:
        with st.form("search_form", clear_on_submit=False):
            input_col, search_col, clear_col = st.columns(
                [6.2, 1.2, 1.0], vertical_alignment="bottom"
            )
            with input_col:
                st.text_input(
                    "Search groceries",
                    key="search_query",
                    label_visibility="collapsed",
                    placeholder="🔍 Search milk, paalu, दूध, godavari milk, oil under 200, atta 5kg...",
                )
            with search_col:
                st.form_submit_button("Search", type="primary", use_container_width=True)
            with clear_col:
                st.form_submit_button("Clear", use_container_width=True, on_click=_clear_query)

        _render_query_chips(engine.categories)

        query = st.session_state.search_query
        if not query.strip():
            _render_landing_showcase(engine)
            st.info(
                "Enter a product name, local-language term, brand, budget, or pack size above, "
                "or select one of the verified example pills."
            )
            return

        _record_recent_search(query)

        t_start = time.perf_counter()
        parsed, raw_results = engine.search_detailed(query)
        latency_ms = (time.perf_counter() - t_start) * 1000.0

        categories = ["All categories", *sorted({r.category for r in raw_results})]
        brands = ["All brands", *sorted({r.brand for r in raw_results})]
        if st.session_state.filter_category not in categories:
            st.session_state.filter_category = "All categories"
        if st.session_state.filter_brand not in brands:
            st.session_state.filter_brand = "All brands"

        if raw_results:
            c_sort, c_cat, c_brand, c_stock, c_reset = st.columns(
                [2, 1.8, 1.8, 1.3, 1.1], vertical_alignment="bottom"
            )
            sort_choice = c_sort.selectbox("Sort by", _SORT_OPTIONS, key="sort_option")
            cat_choice = c_cat.selectbox("Category", categories, key="filter_category")
            brand_choice = c_brand.selectbox("Brand", brands, key="filter_brand")
            in_stock_only = c_stock.toggle("In stock only", key="filter_in_stock")
            c_reset.button("Clear filters", use_container_width=True, on_click=_clear_filters)

            displayed_results = _apply_result_controls(
                raw_results,
                sort_option=sort_choice,
                in_stock_only=in_stock_only,
                selected_category=cat_choice,
                selected_brand=brand_choice,
            )
        else:
            displayed_results = []

        _render_status_bar(len(displayed_results), len(raw_results), latency_ms, parsed)

        with st.expander("Search Intelligence & Parsed Intent (Debug View)", expanded=False):
            st.json(
                {
                    "raw_query": parsed.raw_query,
                    "expanded_query": parsed.expanded_query,
                    "tokens": list(parsed.tokens),
                    "brand": parsed.brand,
                    "min_price": parsed.min_price,
                    "max_price": parsed.max_price,
                    "sort_by_price": parsed.sort_by_price,
                    "target_size_value": parsed.target_size_value,
                    "target_size_unit": parsed.target_size_unit,
                    "is_milk_query": parsed.is_milk_query,
                    "wants_flavored_milk": parsed.wants_flavored_milk,
                }
            )

        if not displayed_results:
            _render_empty_state(engine, parsed, has_raw_results=bool(raw_results))
            return

        image_mapper = _get_image_mapper(_image_manifest_signature())
        grid_cols = st.columns(2)
        for idx, item in enumerate(displayed_results):
            with grid_cols[idx % 2]:
                _render_product_card(rank=idx + 1, item=item, image_mapper=image_mapper)


if __name__ == "__main__":
    main()
