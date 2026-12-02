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

from thelawala_search import ParsedQuery, SearchEngine, SearchResult

DATA_DIR = Path(__file__).resolve().parent / "data"
CATALOG_PATH = DATA_DIR / "catalog.csv"
INVENTORY_PATH = DATA_DIR / "inventory.csv"
LOG_PATH = DATA_DIR / "search_log.jsonl"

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
:root {
    --tw-brand: #0f766e;
    --tw-brand-hover: #0d9488;
    --tw-brand-soft: rgba(15, 118, 110, 0.12);
    --tw-accent: #d97706;
    --tw-surface-glass: rgba(128, 128, 128, 0.07);
    --tw-surface-card: rgba(128, 128, 128, 0.03);
    --tw-border: rgba(128, 128, 128, 0.22);
    --tw-border-strong: rgba(15, 118, 110, 0.35);
    --tw-success-bg: rgba(22, 163, 74, 0.13);
    --tw-success-fg: #15803d;
    --tw-warn-bg: rgba(217, 119, 6, 0.14);
    --tw-warn-fg: #b45309;
    --tw-muted-bg: rgba(100, 116, 139, 0.15);
    --tw-radius-md: 12px;
    --tw-radius-lg: 16px;
    --tw-radius-pill: 999px;
    --tw-shadow-sm: 0 2px 12px rgba(0, 0, 0, 0.05);
    --tw-shadow-hover: 0 8px 22px rgba(15, 118, 110, 0.11);
}

.block-container {
    padding-top: 1.5rem !important;
    padding-bottom: 2.5rem !important;
    max-width: 1120px !important;
}

.tw-hero {
    padding: 1.15rem 1.4rem;
    border-radius: var(--tw-radius-lg);
    background: linear-gradient(135deg, var(--tw-brand-soft), var(--tw-surface-glass));
    backdrop-filter: blur(12px);
    -webkit-backdrop-filter: blur(12px);
    border: 1px solid var(--tw-border);
    box-shadow: var(--tw-shadow-sm);
    margin-bottom: 0.9rem;
}

.tw-brand-row {
    display: flex;
    align-items: center;
    gap: 0.7rem;
    margin-bottom: 0.35rem;
}

.tw-brand-badge {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 2.2rem;
    height: 2.2rem;
    border-radius: 10px;
    background: var(--tw-brand);
    color: #ffffff;
    font-weight: 700;
    font-size: 1rem;
    letter-spacing: 0.03em;
    box-shadow: 0 2px 8px rgba(15, 118, 110, 0.28);
}

.tw-hero-title {
    margin: 0;
    font-size: 1.55rem;
    font-weight: 700;
    line-height: 1.2;
}

.tw-hero-subtitle {
    margin: 0;
    font-size: 0.94rem;
    opacity: 0.86;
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
    padding: 0.9rem 1rem;
    border-radius: var(--tw-radius-md);
    background: var(--tw-surface-card);
    border: 1px solid var(--tw-border);
    box-shadow: var(--tw-shadow-sm);
    transition: transform 0.16s ease, box-shadow 0.16s ease, border-color 0.16s ease;
    margin-bottom: 0.75rem;
}

.tw-card:hover {
    transform: translateY(-2px);
    box-shadow: var(--tw-shadow-hover);
    border-color: var(--tw-border-strong);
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


@st.cache_resource(show_spinner="Loading catalog and building search index...")
def _get_engine(signatures: tuple[tuple[str, int, int], ...]) -> SearchEngine:
    """Initialize and cache SearchEngine once per dataset version."""
    _ = signatures  # used by Streamlit as cache key
    return SearchEngine.from_files(
        catalog_path=CATALOG_PATH,
        inventory_path=INVENTORY_PATH,
        log_path=LOG_PATH if LOG_PATH.exists() else None,
    )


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


def _render_product_card(rank: int, item: SearchResult) -> None:
    """Render a single scannable commerce product card."""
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

    st.markdown(
        f"""
        <div class="tw-card">
            <div class="tw-card-header">
                <p class="tw-card-title">{icon} {rank}. {safe_name}</p>
                <span class="tw-card-price">₹{item.price:.2f}</span>
            </div>
            <div class="tw-card-meta">
                <strong>{safe_brand}</strong> {own_brand_html} · {safe_cat} · {safe_size}
            </div>
            <div class="tw-badge-row">
                <span class="tw-stock-pill {stock_css}">{safe_stock}</span>
                <span class="tw-sku-tag">SKU: {safe_sku}</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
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

    try:
        engine = _get_engine(_file_signatures())
    except (FileNotFoundError, ValueError) as exc:
        st.error(
            f"Unable to load catalog datasets: {html.escape(str(exc))}. "
            "Verify that data/catalog.csv and data/inventory.csv exist."
        )
        return

    _render_hero()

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

    grid_cols = st.columns(2)
    for idx, item in enumerate(displayed_results):
        with grid_cols[idx % 2]:
            _render_product_card(rank=idx + 1, item=item)


if __name__ == "__main__":
    main()
