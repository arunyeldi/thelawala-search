"""Optional Streamlit UI helpers (example query buttons and parsed-intent debug view)."""

from __future__ import annotations

import streamlit as st

from thelawala_search import ParsedQuery, SearchResult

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


def _set_example_query(value: str) -> None:
    st.session_state.search_query = value


def render_example_chips() -> None:
    """Render quick-click example query buttons below the search input."""
    st.caption("Try an example query:")
    cols = st.columns(5)
    for idx, example in enumerate(EXAMPLE_QUERIES):
        cols[idx % 5].button(
            example,
            key=f"extra_example_{idx}",
            use_container_width=True,
            on_click=_set_example_query,
            args=(example,),
        )


def render_search_metadata(
    parsed: ParsedQuery,
    results: list[SearchResult],
    latency_ms: float,
) -> None:
    """Render search response-time metric and parsed query intent details."""
    st.caption(f"Returned {len(results)} results in {latency_ms:.2f} ms")
    with st.expander("Parsed Query Intent (Debug View)", expanded=False):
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
