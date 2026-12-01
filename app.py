"""Streamlit interactive search application for Thelawala Grocery Search."""

from __future__ import annotations

import sys
import time
from pathlib import Path

import streamlit as st

_SRC_DIR = Path(__file__).resolve().parent / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from thelawala_search import SearchEngine, SearchResult

DATA_DIR = Path(__file__).resolve().parent / "data"
CATALOG_PATH = DATA_DIR / "catalog.csv"
INVENTORY_PATH = DATA_DIR / "inventory.csv"
LOG_PATH = DATA_DIR / "search_log.jsonl"

EXAMPLE_QUERIES: tuple[str, ...] = (
    "milk",
    "oil under 200",
    "paalu",
    "kandi pappu",
    "godavari milk",
    "atta 5kg",
    "MILK CHOCOLAATE",
    "cheap rice",
)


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


def _format_stock_label(result: SearchResult) -> str:
    """Format user-facing stock label and restock ETA when known."""
    if result.is_in_stock:
        return "In stock"
    if result.stock_status == "unknown":
        return "Out of stock (Stock unknown)"
    if result.restock_eta:
        return f"Out of stock (Restock ETA: {result.restock_eta})"
    return "Out of stock"


def main() -> None:
    """Render the Thelawala Grocery Search Streamlit interface."""
    st.set_page_config(
        page_title="Thelawala Grocery Search",
        page_icon="🛒",
        layout="centered",
    )

    st.title("Thelawala Grocery Search")
    st.caption(
        "Local hybrid search across English, Telugu, Hindi, typos, brands, budgets, and pack sizes."
    )

    try:
        engine = _get_engine(_file_signatures())
    except (FileNotFoundError, ValueError) as exc:
        st.error(f"Failed to initialize search engine: {exc}")
        return

    if "search_query" not in st.session_state:
        st.session_state.search_query = ""

    st.markdown("**Try an example:**")
    cols = st.columns(4)
    for idx, sample in enumerate(EXAMPLE_QUERIES):
        if cols[idx % 4].button(sample, key=f"example_{idx}", use_container_width=True):
            st.session_state.search_query = sample

    query = st.text_input(
        "Search groceries",
        key="search_query",
        placeholder="e.g. milk, paalu, oil under 200, godavari milk, atta 5kg",
    )

    if not query.strip():
        st.info("Enter a product name, local term, brand, budget, or pack size to search.")
        return

    t_start = time.perf_counter()
    parsed, results = engine.search_detailed(query)
    latency_ms = (time.perf_counter() - t_start) * 1000.0

    m1, m2 = st.columns(2)
    m1.metric("Results returned", len(results))
    m2.metric("Search latency", f"{latency_ms:.2f} ms")

    with st.expander("Parsed Query Details"):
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

    if not results:
        st.warning("No matching products found.")
        return

    for rank, item in enumerate(results, start=1):
        with st.container(border=True):
            left, right = st.columns([3, 1])
            left.markdown(f"**{rank}. {item.name}**")
            left.caption(f"{item.brand} · {item.category} · {item.size} · `{item.sku_id}`")
            right.markdown(f"**₹{item.price:.2f}**")
            stock_text = _format_stock_label(item)
            if item.is_in_stock:
                st.success(stock_text)
            else:
                st.warning(stock_text)


if __name__ == "__main__":
    main()
