"""Automated tests for Thelawala Grocery Search."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from thelawala_search import (
    GoldenQueryCase,
    SearchEngine,
    evaluate_search,
    load_catalog_data,
    parse_query,
    run_batch,
    summarize_search_log,
)
from thelawala_search.batch import main as batch_main
from thelawala_search.data_loader import normalize_text, parse_size
from thelawala_search.log_signals import load_search_log_signals

DATA_DIR = Path(__file__).resolve().parents[1] / "data"


class TestDataLoaderUnit:
    """Unit tests for data_loader helpers and validation rules."""

    def test_parse_size_canonical_conversions(self) -> None:
        assert parse_size("500 ml") == (500.0, "ml")
        assert parse_size("1 L") == (1000.0, "ml")
        assert parse_size("20LTR") == (20000.0, "ml")
        assert parse_size("250 g") == (250.0, "g")
        assert parse_size("5 kg") == (5000.0, "g")
        assert parse_size("4 pcs") == (4.0, "pcs")
        assert parse_size("1 pc") == (1.0, "pcs")
        assert parse_size("unknown") == (None, None)
        assert parse_size("") == (None, None)

    def test_normalize_text(self) -> None:
        assert normalize_text("  Full   Cream  MILK ") == "full cream milk"
        assert normalize_text(None) == ""

    def test_missing_file_raises_file_not_found(self, tmp_path: Path) -> None:
        inv = tmp_path / "inventory.csv"
        inv.write_text("sku_id,stock_qty,status,restock_eta,updated_at\n", encoding="utf-8")
        with pytest.raises(FileNotFoundError):
            load_catalog_data(tmp_path / "missing.csv", inv)

    def test_missing_columns_raises_value_error(self, tmp_path: Path) -> None:
        cat = tmp_path / "catalog.csv"
        inv = tmp_path / "inventory.csv"
        cat.write_text("sku_id,name\nSKU1,Milk\n", encoding="utf-8")
        inv.write_text("sku_id,stock_qty,status,restock_eta,updated_at\n", encoding="utf-8")
        with pytest.raises(ValueError, match="missing required columns"):
            load_catalog_data(cat, inv)

    def test_excludes_discontinued_and_marks_unknown_stock(self, tmp_path: Path) -> None:
        cat = tmp_path / "catalog.csv"
        inv = tmp_path / "inventory.csv"
        cat.write_text(
            "sku_id,name,brand,category,size,price,supplier,description\n"
            "S1,Milk,Amul,Dairy,500 ml,30.0,SupA,Fresh\n"
            "S2,Old Milk,Amul,Dairy,500 ml,25.0,SupA,Old\n"
            "S3,Curd,Thela Fresh,Dairy,400 g,40.0,SupA,\n"
            "S4,Ghee,Thela Select,Edible Oils,1 L,500.0,SupA,\n"
            "S5,Bad Price,Amul,Dairy,1 L,0,SupA,\n",
            encoding="utf-8",
        )
        inv.write_text(
            "sku_id,stock_qty,status,restock_eta,updated_at\n"
            "S1,10,in_stock,,2026-08-01\n"
            "S2,0,discontinued,,2026-08-01\n"
            "S3,0,out_of_stock,2026-08-10,2026-08-01\n",
            encoding="utf-8",
        )

        df = load_catalog_data(cat, inv)
        assert list(df["sku_id"]) == ["S1", "S3", "S4"]

        by_sku = df.set_index("sku_id")
        assert bool(by_sku.loc["S1", "is_in_stock"]) is True
        assert by_sku.loc["S1", "stock_status"] == "in_stock"

        assert bool(by_sku.loc["S3", "is_in_stock"]) is False
        assert by_sku.loc["S3", "stock_status"] == "out_of_stock"
        assert by_sku.loc["S3", "restock_eta"] == "2026-08-10"
        assert bool(by_sku.loc["S3", "is_private_label"]) is True

        assert bool(by_sku.loc["S4", "is_in_stock"]) is False
        assert by_sku.loc["S4", "stock_status"] == "unknown"
        assert by_sku.loc["S4", "restock_eta"] is None
        assert bool(by_sku.loc["S4", "is_private_label"]) is True


class TestDataLoaderDataset:
    """Integration checks against the supplied assignment datasets."""

    def test_loads_supplied_datasets_and_enforces_business_policies(self) -> None:
        df = load_catalog_data(DATA_DIR / "catalog.csv", DATA_DIR / "inventory.csv")
        # 1100 catalog rows minus 12 discontinued SKUs = 1088 active/unknown SKUs
        assert len(df) == 1088
        assert "discontinued" not in set(df["stock_status"])
        assert (df["stock_status"] == "in_stock").sum() == 871
        assert (df["stock_status"] == "out_of_stock").sum() == 187
        assert (df["stock_status"] == "unknown").sum() == 30
        assert df["size_value"].notna().all()
        assert df["size_unit"].isin(["g", "ml", "pcs"]).all()
        assert (df["price"] > 0).all()


class TestQueryParserUnit:
    """Unit tests for query normalization, aliases, constraints, and intent."""

    KNOWN_BRANDS = ("Godavari", "Gold Winner", "Harvest Gold", "Amul", "Thela Fresh")

    def test_empty_and_whitespace_queries(self) -> None:
        for raw in ("", "   ", None):
            parsed = parse_query(raw, self.KNOWN_BRANDS)
            assert parsed.normalized_query == ""
            assert parsed.tokens == ()
            assert parsed.brand is None
            assert parsed.max_price is None

    def test_local_language_and_synonym_expansion(self) -> None:
        assert parse_query("paalu").tokens == ("milk",)
        assert parse_query("పాలు").tokens == ("milk",)
        assert parse_query("दूध").tokens == ("milk",)
        assert parse_query("పెరుగు").tokens == ("curd",)
        assert parse_query("kandi pappu").tokens == ("toor", "dal")
        assert parse_query("కందిపప్పు").tokens == ("toor", "dal")
        assert parse_query("biyyam").tokens == ("rice",)
        assert parse_query("चावल").tokens == ("rice",)
        assert parse_query("eggplant").tokens == ("brinjal",)
        assert parse_query("vankaya").tokens == ("brinjal",)
        assert parse_query("munagakaya").tokens == ("drumstick",)
        assert parse_query("red lentils").tokens == ("masoor", "dal")

    def test_brand_extraction_avoids_partial_false_positives(self) -> None:
        parsed_brand = parse_query("godavari paalu", self.KNOWN_BRANDS)
        assert parsed_brand.brand == "godavari"
        assert parsed_brand.tokens == ("godavari", "milk")
        assert parsed_brand.is_milk_query is True

        parsed_unknown = parse_query("deccan gold oil", self.KNOWN_BRANDS)
        assert parsed_unknown.brand is None
        assert parsed_unknown.tokens == ("deccan", "gold", "oil")

    def test_price_and_cheapest_extraction(self) -> None:
        parsed_max = parse_query("oil under 200", self.KNOWN_BRANDS)
        assert parsed_max.max_price == 200.0
        assert parsed_max.min_price is None
        assert parsed_max.tokens == ("oil",)

        parsed_min = parse_query("rice above 100", self.KNOWN_BRANDS)
        assert parsed_min.min_price == 100.0
        assert parsed_min.tokens == ("rice",)

        parsed_cheap = parse_query("cheapest milk", self.KNOWN_BRANDS)
        assert parsed_cheap.sort_by_price is True
        assert parsed_cheap.tokens == ("milk",)
        assert parsed_cheap.is_milk_query is True

    def test_pack_size_extraction(self) -> None:
        p1 = parse_query("atta 5kg", self.KNOWN_BRANDS)
        assert p1.target_size_value == 5000.0
        assert p1.target_size_unit == "g"
        assert p1.tokens == ("atta",)

        p2 = parse_query("milk 1 litre", self.KNOWN_BRANDS)
        assert p2.target_size_value == 1000.0
        assert p2.target_size_unit == "ml"
        assert p2.tokens == ("milk",)

    def test_milk_vs_flavored_milk_intent(self) -> None:
        plain = parse_query("milk")
        assert plain.is_milk_query is True
        assert plain.wants_flavored_milk is False

        choc = parse_query("MILK CHOCOLAATE")
        assert choc.is_milk_query is True
        assert choc.wants_flavored_milk is True


class TestLogSignalsUnit:
    """Unit and dataset tests for historical search signal extraction."""

    def test_missing_log_file_raises_file_not_found(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            load_search_log_signals(tmp_path / "missing.jsonl")

    def test_malformed_lines_sponsored_and_browse_weighting(self, tmp_path: Path) -> None:
        log_file = tmp_path / "search_log.jsonl"
        log_file.write_text(
            '{"query": "milk", "results_count": 5, "events": ['
            '{"sku_id": "S1", "action": "add_to_cart", "source": "search", "position": 1, "sponsored": false},'
            '{"sku_id": "S2", "action": "click", "source": "search", "position": 2, "sponsored": false},'
            '{"sku_id": "S3", "action": "add_to_cart", "source": "search", "position": 1, "sponsored": true},'
            '{"sku_id": "S4", "action": "click", "source": "browse", "position": 1, "sponsored": false}'
            ']}\n'
            "not-valid-json\n"
            '{"query": "   ", "results_count": 0, "events": ['
            '{"sku_id": "S4", "action": "add_to_cart", "source": "browse", "position": 1, "sponsored": false}'
            ']}\n',
            encoding="utf-8",
        )

        signals = load_search_log_signals(log_file, valid_skus={"S1", "S2", "S3", "S4"})
        assert signals.valid_records == 2
        assert signals.malformed_lines == 1

        # Sponsored S3 is excluded
        assert signals.get_query_affinity("milk", "S3") == 0.0
        assert signals.get_global_popularity("S3") == 0.0

        # Browse S4 contributes to global popularity, not query affinity
        assert signals.get_query_affinity("milk", "S4") == 0.0
        assert signals.get_global_popularity("S4") > 0.0

        # Organic search add_to_cart (S1) outranks click (S2)
        assert signals.get_query_affinity("milk", "S1") == 1.0
        assert 0.0 < signals.get_query_affinity("milk", "S2") < 1.0
        assert signals.get_candidate_skus("milk") == {"S1", "S2"}

    def test_loads_supplied_search_log(self) -> None:
        df = load_catalog_data(DATA_DIR / "catalog.csv", DATA_DIR / "inventory.csv")
        valid_skus = set(df["sku_id"])
        signals = load_search_log_signals(DATA_DIR / "search_log.jsonl", valid_skus=valid_skus)

        assert signals.valid_records == 6500
        assert signals.malformed_lines == 0
        assert len(signals.global_sku_scores) > 0
        assert len(signals.query_sku_scores) > 0
        assert all(0.0 <= score <= 1.0 for score in signals.global_sku_scores.values())


@pytest.fixture(scope="module")
def shared_engine() -> SearchEngine:
    return SearchEngine.from_files(
        DATA_DIR / "catalog.csv",
        DATA_DIR / "inventory.csv",
        DATA_DIR / "search_log.jsonl",
    )


@pytest.fixture(scope="module")
def shared_catalog_df():
    return load_catalog_data(DATA_DIR / "catalog.csv", DATA_DIR / "inventory.csv")


class TestSearchEngineIntegration:
    """Integration and business-rule tests for SearchEngine on supplied datasets."""

    def test_empty_whitespace_and_unsupported_queries(self, shared_engine: SearchEngine) -> None:
        for query in ("", "   ", None, "fish", "phone recharge", "xyz123random"):
            assert shared_engine.search(query) == []

    def test_result_cap_and_valid_non_discontinued_skus(
        self, shared_engine: SearchEngine, shared_catalog_df
    ) -> None:
        valid_skus = set(shared_catalog_df["sku_id"])
        for query in ("milk", "rice", "shampoo", "paalu", "kandi pappu", "दूध", "పెరుగు"):
            results = shared_engine.search(query)
            assert 1 <= len(results) <= 10
            assert all(sku in valid_skus for sku in results)
            assert len(results) == len(set(results))

    def test_inventory_tiering_in_stock_before_out_of_stock(self, shared_engine: SearchEngine) -> None:
        for query in ("milk", "rice", "shampoo", "atta 5kg"):
            _, detailed = shared_engine.search_detailed(query)
            seen_out_of_stock = False
            for item in detailed:
                if not item.is_in_stock:
                    seen_out_of_stock = True
                elif seen_out_of_stock:
                    pytest.fail(f"In-stock SKU {item.sku_id} appeared after out-of-stock for {query!r}")

    def test_generic_milk_prioritizes_plain_dairy_milk(self, shared_engine: SearchEngine) -> None:
        _, detailed = shared_engine.search_detailed("milk")
        assert len(detailed) > 0
        top_names = [r.name.lower() for r in detailed[:5]]
        assert all("chocolate" not in n and "powder" not in n for n in top_names)

    def test_typo_tolerance_panner_and_milk_chocolaate(self, shared_engine: SearchEngine) -> None:
        _, paneer_res = shared_engine.search_detailed("panner")
        assert len(paneer_res) > 0
        assert any("paneer" in r.name.lower() for r in paneer_res[:5])

        _, choc_res = shared_engine.search_detailed("MILK CHOCOLAATE")
        assert len(choc_res) > 0
        assert "chocolate milk" in choc_res[0].name.lower()

    def test_brand_prioritization_godavari_milk(self, shared_engine: SearchEngine) -> None:
        _, detailed = shared_engine.search_detailed("godavari milk")
        assert len(detailed) > 0
        assert detailed[0].brand.lower() == "godavari"
        assert "milk" in detailed[0].name.lower()

    def test_hard_budget_constraints(self, shared_engine: SearchEngine) -> None:
        for query, max_p in (("oil under 200", 200.0), ("soap under 50", 50.0)):
            _, detailed = shared_engine.search_detailed(query)
            assert len(detailed) > 0
            assert all(r.price <= max_p for r in detailed)
        # Catalog has no ghee products, so budget query returns empty cleanly
        assert shared_engine.search("ghee under 500") == []

    def test_pack_size_matching_atta_5kg(self, shared_engine: SearchEngine) -> None:
        _, detailed = shared_engine.search_detailed("atta 5kg")
        assert len(detailed) > 0
        assert "5 kg" in detailed[0].size.lower()

    def test_cheapest_queries_sort_by_price_within_in_stock_tier(
        self, shared_engine: SearchEngine
    ) -> None:
        for query in ("cheap rice", "cheapest milk"):
            _, detailed = shared_engine.search_detailed(query)
            assert len(detailed) > 0
            in_stock_prices = [r.price for r in detailed if r.is_in_stock]
            assert in_stock_prices == sorted(in_stock_prices)

    def test_local_language_and_synonym_queries(self, shared_engine: SearchEngine) -> None:
        for q, expected in (
            ("paalu", "milk"),
            ("दूध", "milk"),
            ("పెరుగు", "curd"),
            ("kandi pappu", "toor dal"),
            ("eggplant", "brinjal"),
            ("red lentils", "masoor dal"),
            ("munagakaya", "drumstick"),
        ):
            _, detailed = shared_engine.search_detailed(q)
            assert len(detailed) > 0
            assert expected in detailed[0].name.lower()


class TestBatchSearch:
    """Unit and integration tests for batch search runner and CLI."""

    def test_missing_input_file_raises_and_cli_returns_nonzero(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            run_batch(tmp_path / "missing.txt", tmp_path / "out.jsonl")

        exit_code = batch_main(
            ["--input", str(tmp_path / "missing.txt"), "--output", str(tmp_path / "out.jsonl")]
        )
        assert exit_code == 1

    def test_batch_preserves_order_queries_and_valid_jsonl(
        self, tmp_path: Path, shared_engine: SearchEngine, shared_catalog_df
    ) -> None:
        queries = [
            "milk",
            "oil under 200",
            "दूध",
            "  ",
            "xyz123random",
            "atta 5kg",
        ]
        in_file = tmp_path / "queries.txt"
        out_file = tmp_path / "results.jsonl"
        in_file.write_text("\n".join(queries) + "\n", encoding="utf-8")

        count = run_batch(in_file, out_file, engine=shared_engine)
        assert count == len(queries)

        valid_skus = set(shared_catalog_df["sku_id"])
        lines = out_file.read_text(encoding="utf-8").splitlines()
        assert len(lines) == len(queries)

        parsed_rows = [json.loads(line) for line in lines]
        assert [row["query"] for row in parsed_rows] == queries

        for row in parsed_rows:
            assert isinstance(row["results"], list)
            assert len(row["results"]) <= 10
            assert all(sku in valid_skus for sku in row["results"])

        assert parsed_rows[3]["results"] == []
        assert parsed_rows[4]["results"] == []
        assert len(parsed_rows[0]["results"]) > 0
        assert len(parsed_rows[2]["results"]) > 0


class TestBackendAcceptanceAndScalability:
    """End-to-end acceptance checks across all 23 required scenarios and 20k scale."""

    REQUIRED_QUERIES = [
        "milk",
        "rice",
        "shampoo",
        "paalu",
        "kandi pappu",
        "दूध",
        "పెరుగు",
        "panner",
        "MILK CHOCOLAATE",
        "godavari milk",
        "deccan gold oil",
        "oil under 200",
        "ghee under 500",
        "atta 5kg",
        "cheap rice",
        "cheapest milk",
        "eggplant",
        "red lentils",
        "fish",
        "phone recharge",
        "xyz123random",
        "",
        "   ",
    ]

    def test_all_required_queries_via_batch_and_engine(
        self, tmp_path: Path, shared_engine: SearchEngine, shared_catalog_df
    ) -> None:
        valid_skus = set(shared_catalog_df["sku_id"])
        in_file = tmp_path / "all_queries.txt"
        out_file = tmp_path / "all_results.jsonl"
        in_file.write_text("\n".join(self.REQUIRED_QUERIES) + "\n", encoding="utf-8")

        processed = run_batch(in_file, out_file, engine=shared_engine)
        assert processed == len(self.REQUIRED_QUERIES)

        rows = [json.loads(line) for line in out_file.read_text(encoding="utf-8").splitlines()]
        assert [r["query"] for r in rows] == self.REQUIRED_QUERIES
        for row in rows:
            assert len(row["results"]) <= 10
            assert all(sku in valid_skus for sku in row["results"])

        # Determinism check
        assert shared_engine.search("milk") == shared_engine.search("milk")
        # deccan gold oil returns oil products without locking onto unrelated brands
        _, deccan_res = shared_engine.search_detailed("deccan gold oil")
        assert len(deccan_res) > 0
        assert any("oil" in r.name.lower() for r in deccan_res)

    def test_scalability_20000_products(self, shared_catalog_df) -> None:
        # Replicate catalog rows to 20,000 synthetic SKUs (test-only fixture)
        repeats = (20000 // len(shared_catalog_df)) + 1
        scaled = pd.concat([shared_catalog_df] * repeats, ignore_index=True).iloc[:20000].copy()
        scaled["sku_id"] = [f"SCALE{i:05d}" for i in range(20000)]

        engine_20k = SearchEngine(scaled)
        assert engine_20k.product_count == 20000

        for q in ("milk", "panner", "oil under 200", "godavari milk", "atta 5kg"):
            res = engine_20k.search(q)
            assert 1 <= len(res) <= 10


class TestStreamlitUI:
    """UI integration tests using Streamlit AppTest on app.py."""

    APP_PATH = str(Path(__file__).resolve().parents[1] / "app.py")

    def test_landing_search_clear_filters_and_empty_states(self) -> None:
        at = AppTest.from_file(self.APP_PATH, default_timeout=30)
        at.run()
        assert not at.exception
        assert len(at.info) >= 1

        # Search via form
        at.text_input[0].set_value("godavari milk")
        [b for b in at.button if b.label == "Search"][0].click().run()
        assert not at.exception
        assert "godavari milk" in at.session_state["recent_searches"]
        assert any("tw-status-bar" in m.value and "\n" not in m.value for m in at.markdown)

        # Toggle In stock only and sort by Price
        at.toggle[0].set_value(True).run()
        assert not at.exception
        at.selectbox[0].select("Price: Low to High").run()
        assert not at.exception

        # Clear filters
        [b for b in at.button if b.label == "Clear filters"][0].click().run()
        assert not at.exception
        assert at.session_state["sort_option"] == "Relevance (Default)"
        assert at.session_state["filter_in_stock"] is False

        # Budget empty state
        at.text_input[0].set_value("oil under 5")
        [b for b in at.button if b.label == "Search"][0].click().run()
        assert not at.exception
        assert "under ₹5" in at.warning[0].value

        # Unsupported query empty state
        at.text_input[0].set_value("fish")
        [b for b in at.button if b.label == "Search"][0].click().run()
        assert not at.exception
        assert "fish" in at.warning[0].value

        # Verify Analytics & Quality tab renders evaluation and log tables
        assert len(at.tabs) == 2
        assert len(at.dataframe) == 3

        # Clear query button
        [b for b in at.button if b.label == "Clear"][0].click().run()
        assert not at.exception
        assert at.session_state["search_query"] == ""


def _build_rule_defined_golden_cases(catalog_df: pd.DataFrame) -> list[GoldenQueryCase]:
    """Construct rule-defined golden relevance judgments from catalog attributes."""
    in_stock = catalog_df[catalog_df["is_in_stock"]]

    def skus_where(mask: pd.Series) -> frozenset[str]:
        return frozenset(in_stock.loc[mask, "sku_id"].astype(str))

    plain_milk_mask = (
        in_stock["name_norm"].str.contains(r"\bmilk\b", regex=True)
        & ~in_stock["name_norm"].str.contains("chocolate|flavoured|powder", regex=True)
    )
    rice_mask = (
        in_stock["name_norm"].str.contains(r"\brice\b", regex=True)
        & ~in_stock["name_norm"].str.contains("oil", regex=False)
    )

    return [
        GoldenQueryCase("milk", skus_where(plain_milk_mask)),
        GoldenQueryCase("paalu", skus_where(plain_milk_mask)),
        GoldenQueryCase("दूध", skus_where(plain_milk_mask)),
        GoldenQueryCase("cheapest milk", skus_where(plain_milk_mask)),
        GoldenQueryCase("rice", skus_where(rice_mask)),
        GoldenQueryCase("cheap rice", skus_where(rice_mask)),
        GoldenQueryCase("shampoo", skus_where(in_stock["name_norm"].str.contains("shampoo"))),
        GoldenQueryCase("kandi pappu", skus_where(in_stock["name_norm"].str.contains("toor dal"))),
        GoldenQueryCase("పెరుగు", skus_where(in_stock["name_norm"].str.contains("curd"))),
        GoldenQueryCase("panner", skus_where(in_stock["name_norm"].str.contains("paneer"))),
        GoldenQueryCase("MILK CHOCOLAATE", skus_where(in_stock["name_norm"].str.contains("chocolate milk"))),
        GoldenQueryCase(
            "godavari milk",
            skus_where(plain_milk_mask & (in_stock["brand_norm"] == "godavari")),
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


class TestSearchEvaluation:
    """Reproducible IR evaluation comparing lexical, fuzzy, hybrid, and full modes."""

    def test_full_pipeline_outperforms_lexical_baseline(
        self, shared_engine: SearchEngine, shared_catalog_df: pd.DataFrame
    ) -> None:
        cases = _build_rule_defined_golden_cases(shared_catalog_df)

        lexical_report = evaluate_search(shared_engine, cases, mode="lexical")
        fuzzy_report = evaluate_search(shared_engine, cases, mode="fuzzy")
        hybrid_report = evaluate_search(shared_engine, cases, mode="hybrid")
        full_report = evaluate_search(shared_engine, cases, mode="full")

        assert full_report.total_queries == 23
        assert full_report.search_success_rate == 1.0
        assert full_report.zero_result_rate == 0.0
        assert full_report.precision_at_k > lexical_report.precision_at_k
        assert full_report.ndcg_at_k > lexical_report.ndcg_at_k
        assert full_report.search_success_rate > lexical_report.search_success_rate
        assert hybrid_report.search_success_rate >= fuzzy_report.search_success_rate


class TestQueryAssistance:
    """Tests for precomputed autocomplete suggestions and zero-result recovery."""

    def test_suggest_queries_prefix_typo_and_empty(self, shared_engine: SearchEngine) -> None:
        assert len(shared_engine.suggest_queries("", limit=5)) == 5
        godavari = shared_engine.suggest_queries("goda", limit=5)
        assert "godavari" in godavari
        typo = shared_engine.suggest_queries("panner", limit=5)
        assert "paneer" in typo

    def test_suggest_recovery_for_tight_budget_and_unsupported(
        self, shared_engine: SearchEngine
    ) -> None:
        budget_rec = shared_engine.suggest_recovery("oil under 5")
        assert "oil" in budget_rec

        unsupported_rec = shared_engine.suggest_recovery("xyz123random")
        assert len(unsupported_rec) > 0
        assert all(len(shared_engine.search(q, limit=1)) > 0 for q in unsupported_rec)


class TestSearchAnalytics:
    """Tests for historical search-log analytics summary."""

    def test_summarize_supplied_search_log(self) -> None:
        summary = summarize_search_log(DATA_DIR / "search_log.jsonl")
        assert summary.total_searches == 6500
        assert summary.zero_result_searches == 819
        assert summary.successful_searches == 5681
        assert summary.blank_queries == 161
        assert summary.malformed_lines == 0
        assert summary.total_events == 5910
        assert summary.sponsored_events == 708
        assert summary.browse_events == 2607
        assert summary.organic_search_clicks == 1273
        assert summary.organic_search_carts == 1322
        assert (
            summary.sponsored_events
            + summary.browse_events
            + summary.organic_search_clicks
            + summary.organic_search_carts
            == summary.total_events
        )
        assert len(summary.top_queries) == 10









