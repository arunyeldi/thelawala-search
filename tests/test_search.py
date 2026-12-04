"""Automated tests for Thelawala Grocery Search."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

ROOT_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from extras.evaluation import build_golden_cases, evaluate_search
from thelawala_search import (
    SearchEngine,
    clean_catalog_text,
    load_catalog_data,
    load_search_log_signals,
    normalize_price_rupees,
    normalize_text,
    parse_query,
    parse_size,
    run_batch,
)
from thelawala_search.batch import main as batch_main

DATA_DIR = ROOT_DIR / "data"


class TestDataLoader:
    """Unit and dataset checks for cleaning, pricing, sizes, duplicates, and stock."""

    def test_parse_size_canonical_conversions(self) -> None:
        assert parse_size("500 ml") == (500.0, "ml")
        assert parse_size("1 L") == (1000.0, "ml")
        assert parse_size("20LTR") == (20000.0, "ml")
        assert parse_size("0.5LTR") == (500.0, "ml")
        assert parse_size("250gm") == (250.0, "g")
        assert parse_size("5 kg") == (5000.0, "g")
        assert parse_size("4 NOS") == (4.0, "pcs")
        assert parse_size("Pack of 4") == (4.0, "pcs")
        assert parse_size("6 pieces") == (6.0, "pcs")
        assert parse_size("") == (None, None)

    def test_price_normalization_and_typo_cleanup(self) -> None:
        assert normalize_price_rupees(16700, "metro_feed", "Atta, Rice & Dal") == 167.0
        assert normalize_price_rupees(22264, "thela_direct", "Fruits & Vegetables") == 222.64
        assert normalize_price_rupees(1012, "local_vendor", "Fruits & Vegetables") == 10.12
        assert normalize_price_rupees(111, "local_vendor", "Fruits & Vegetables") == 111.0
        assert normalize_text("  Full   Cream  MILK ") == "full cream milk"
        assert clean_catalog_text("Purely Bath Soap - Ltrime") == "purely bath soap - lime"
        assert clean_catalog_text("Krishna Valley Tonned Milk") == "krishna valley toned milk"
        assert clean_catalog_text("Thela Select Turmaric Powder") == "thela select turmeric powder"

    def test_missing_file_and_missing_columns(self, tmp_path: Path) -> None:
        inv = tmp_path / "inventory.csv"
        inv.write_text("sku_id,stock_qty,status,restock_eta,updated_at\n", encoding="utf-8")
        with pytest.raises(FileNotFoundError):
            load_catalog_data(tmp_path / "missing.csv", inv)

        cat = tmp_path / "catalog.csv"
        cat.write_text("sku_id,name\nTW1,Milk\n", encoding="utf-8")
        with pytest.raises(ValueError, match="missing required columns"):
            load_catalog_data(cat, inv)

    def test_excludes_discontinued_and_flags_unknown_inventory(self, tmp_path: Path) -> None:
        cat = tmp_path / "catalog.csv"
        inv = tmp_path / "inventory.csv"
        cat.write_text(
            "sku_id,name,brand,category,size,price,supplier,description\n"
            "TW1,Milk,Godavari Dairy,Dairy & Eggs,500 ml,30,thela_direct,Fresh\n"
            "TW2,Old Milk,Godavari Dairy,Dairy & Eggs,500 ml,25,thela_direct,Old\n"
            "TW3,Curd,Thela Fresh,Dairy & Eggs,400 g,40,thela_direct,\n"
            "TW4,Ghee,Thela Select,Dairy & Eggs,1 L,500,thela_direct,\n"
            "MF5,Toor Dal,Deccan Gold,Atta Rice & Dal,1 KG,16700,metro_feed,\n",
            encoding="utf-8",
        )
        inv.write_text(
            "sku_id,stock_qty,status,restock_eta,updated_at\n"
            "TW1,10,active,,2026-10-10\n"
            "TW2,0,discontinued,,2026-10-10\n"
            "TW3,0,active,2026-10-20,2026-10-10\n"
            "MF5,5,active,,2026-10-10\n",
            encoding="utf-8",
        )

        df = load_catalog_data(cat, inv)
        assert list(df["sku_id"]) == ["TW1", "TW3", "TW4", "MF5"]
        by_sku = df.set_index("sku_id")
        assert bool(by_sku.loc["TW1", "is_in_stock"]) is True
        assert by_sku.loc["TW3", "stock_status"] == "out_of_stock"
        assert by_sku.loc["TW3", "restock_eta"] == "2026-10-20"
        assert by_sku.loc["TW4", "stock_status"] == "unknown"
        assert bool(by_sku.loc["TW4", "inventory_known"]) is False
        assert float(by_sku.loc["MF5", "price"]) == 167.0

    def test_supplied_datasets_audit_counts(self) -> None:
        df = load_catalog_data(DATA_DIR / "catalog.csv", DATA_DIR / "inventory.csv")
        # 1102 catalog rows minus 82 discontinued SKUs = 1020 rows
        assert len(df) == 1020
        assert "discontinued" not in set(df["stock_status"])
        assert (df["stock_status"] == "unknown").sum() == 41
        assert df["inventory_known"].sum() == 979
        assert df["size_value"].notna().all()
        assert (df["price"] > 0).all()
        assert df["price"].max() < 2000.0


class TestQueryParser:
    """Unit tests for query normalization, multilingual aliases, brands, budgets, and sizes."""

    KNOWN_BRANDS = ("Godavari Dairy", "Deccan Gold", "Thela Fresh", "Thela Select")

    def test_empty_and_whitespace(self) -> None:
        for raw in ("", "   ", None):
            parsed = parse_query(raw, self.KNOWN_BRANDS)
            assert parsed.tokens == ()
            assert parsed.brand is None

    def test_multilingual_and_synonym_expansion(self) -> None:
        assert parse_query("paalu").tokens == ("milk",)
        assert parse_query("పాలు").tokens == ("milk",)
        assert parse_query("दूध").tokens == ("milk",)
        assert parse_query("పెరుగు").tokens == ("curd",)
        assert parse_query("kandi pappu").tokens == ("toor", "dal")
        assert parse_query("కందిపప్పు").tokens == ("toor", "dal")
        assert parse_query("munagakaya").tokens == ("drumstick",)
        assert parse_query("eggplant").tokens == ("brinjal",)
        assert parse_query("red lentils").tokens == ("masoor", "dal")
        assert parse_query("gede paalu").tokens == ("buffalo", "milk")
        assert parse_query("బెల్లం").tokens == ("jaggery",)
        assert parse_query("గుడ్లు").tokens == ("eggs",)

    def test_brand_price_and_size_extraction(self) -> None:
        b = parse_query("godavari milk", self.KNOWN_BRANDS)
        assert b.brand == "godavari dairy"

        p = parse_query("oil under 200", self.KNOWN_BRANDS)
        assert p.max_price == 200.0
        assert p.tokens == ("oil",)

        c = parse_query("cheap rice", self.KNOWN_BRANDS)
        assert c.sort_by_price is True
        assert c.tokens == ("rice",)

        s = parse_query("atta 5kg", self.KNOWN_BRANDS)
        assert s.target_size_value == 5000.0
        assert s.target_size_unit == "g"


class TestLogSignals:
    """Unit and dataset checks for historical search log signal policy (B7)."""

    def test_sponsored_excluded_and_browse_downweighted(self, tmp_path: Path) -> None:
        log_file = tmp_path / "search_log.jsonl"
        log_file.write_text(
            '{"query": "milk", "results_count": 5, "events": ['
            '{"sku_id": "TW1", "action": "add_to_cart", "source": "search", "position": 1, "sponsored": false},'
            '{"sku_id": "TW2", "action": "click", "source": "search", "position": 2, "sponsored": false},'
            '{"sku_id": "TW3", "action": "add_to_cart", "source": "search", "position": 1, "sponsored": true},'
            '{"sku_id": "TW4", "action": "click", "source": "browse", "position": 1, "sponsored": false}'
            ']}\n'
            "bad-json-line\n",
            encoding="utf-8",
        )
        signals = load_search_log_signals(log_file, valid_skus={"TW1", "TW2", "TW3", "TW4"})
        assert signals.valid_records == 1
        assert signals.malformed_lines == 1
        assert signals.get_query_affinity("milk", "TW3") == 0.0
        assert signals.get_global_popularity("TW3") == 0.0
        assert signals.get_query_affinity("milk", "TW4") == 0.0
        assert signals.get_global_popularity("TW4") > 0.0
        assert signals.get_query_affinity("milk", "TW1") == 1.0
        assert 0.0 < signals.get_query_affinity("milk", "TW2") < 1.0

    def test_supplied_search_log_loads_cleanly(self) -> None:
        df = load_catalog_data(DATA_DIR / "catalog.csv", DATA_DIR / "inventory.csv")
        signals = load_search_log_signals(DATA_DIR / "search_log.jsonl", valid_skus=set(df["sku_id"]))
        assert signals.valid_records == 6578
        assert signals.malformed_lines == 0


@pytest.fixture(scope="module")
def shared_engine() -> SearchEngine:
    return SearchEngine.from_files(
        DATA_DIR / "catalog.csv",
        DATA_DIR / "inventory.csv",
        DATA_DIR / "search_log.jsonl",
    )


@pytest.fixture(scope="module")
def shared_catalog_df() -> pd.DataFrame:
    return load_catalog_data(DATA_DIR / "catalog.csv", DATA_DIR / "inventory.csv")


class TestSearchEngine:
    """Integration tests covering all Section 4.2, B1-B7, and Section 10 scenarios."""

    def test_empty_and_unsupported_queries(self, shared_engine: SearchEngine) -> None:
        for query in ("", "   ", None, "fish", "phone recharge", "xyz123random"):
            assert shared_engine.search(query) == []

    def test_result_cap_validity_and_excludes_discontinued_or_unknown(
        self, shared_engine: SearchEngine, shared_catalog_df: pd.DataFrame
    ) -> None:
        allowed_skus = set(
            shared_catalog_df.loc[shared_catalog_df["inventory_known"], "sku_id"].astype(str)
        )
        assert shared_engine.product_count == len(allowed_skus)
        for query in ("milk", "rice", "shampoo", "paalu", "kandi pappu", "दूध", "పెరుగు"):
            res = shared_engine.search(query, limit=50)
            assert 1 <= len(res) <= 10
            assert len(res) == len(set(res))
            assert set(res).issubset(allowed_skus)

    def test_stock_order_in_stock_before_out_of_stock(self, shared_engine: SearchEngine) -> None:
        for query in ("milk", "rice", "shampoo", "munagakaya", "ghee under 500"):
            _, detailed = shared_engine.search_detailed(query)
            seen_oos = False
            for item in detailed:
                if not item.is_in_stock:
                    seen_oos = True
                elif seen_oos:
                    pytest.fail(f"In-stock {item.sku_id} appeared after out-of-stock for {query!r}")

    def test_generic_milk_prioritizes_plain_dairy(self, shared_engine: SearchEngine) -> None:
        _, detailed = shared_engine.search_detailed("milk")
        assert len(detailed) == 10
        for item in detailed[:5]:
            assert item.category == "Dairy & Eggs"
            assert not any(w in item.name.lower() for w in ("chocolate", "flavoured", "powder"))

    def test_typos_panner_and_milk_chocolaate(self, shared_engine: SearchEngine) -> None:
        _, paneer_res = shared_engine.search_detailed("panner")
        assert paneer_res and "paneer" in paneer_res[0].name.lower()

        _, choc_res = shared_engine.search_detailed("MILK CHOCOLAATE")
        assert choc_res and "chocolate" in choc_res[0].name.lower()

    def test_brand_priority(self, shared_engine: SearchEngine) -> None:
        _, godavari = shared_engine.search_detailed("godavari milk")
        assert godavari and godavari[0].brand.lower() == "godavari dairy"
        assert "milk" in godavari[0].name.lower()

        _, deccan = shared_engine.search_detailed("deccan gold oil")
        assert deccan and deccan[0].brand.lower() == "deccan gold"
        assert "oil" in deccan[0].name.lower()

    def test_budget_constraints(self, shared_engine: SearchEngine) -> None:
        for query, max_p in (("oil under 200", 200.0), ("ghee under 500", 500.0), ("apple under 250", 250.0)):
            _, detailed = shared_engine.search_detailed(query)
            assert detailed
            assert all(r.price <= max_p for r in detailed)

    def test_pack_size_matching_atta_5kg(self, shared_engine: SearchEngine) -> None:
        _, detailed = shared_engine.search_detailed("atta 5kg")
        assert detailed
        assert "5 kg" in detailed[0].size.lower()
        assert all("atta" in r.name.lower() for r in detailed)

    def test_cheapest_queries_sort_by_price_on_true_matches(self, shared_engine: SearchEngine) -> None:
        _, rice_res = shared_engine.search_detailed("cheap rice")
        assert rice_res
        assert all("rice" in r.name.lower() and "flour" not in r.name.lower() for r in rice_res)
        assert "sona masoori rice" in rice_res[0].name.lower()
        rice_prices = [r.price for r in rice_res if r.is_in_stock]
        assert rice_prices == sorted(rice_prices)

        _, milk_res = shared_engine.search_detailed("cheapest milk")
        assert milk_res
        assert all("milk" in r.name.lower() for r in milk_res)
        milk_prices = [r.price for r in milk_res if r.is_in_stock]
        assert milk_prices == sorted(milk_prices)

    def test_kandi_pappu_and_red_lentils_do_not_mix_other_dals(self, shared_engine: SearchEngine) -> None:
        _, toor = shared_engine.search_detailed("kandi pappu")
        assert toor
        assert all("toor dal" in r.name.lower() for r in toor)

        _, masoor = shared_engine.search_detailed("red lentils")
        assert masoor
        assert all("masoor dal" in r.name.lower() for r in masoor)

    @pytest.mark.parametrize(
        ("query", "expected"),
        [
            ("paalu", "milk"),
            ("दूध", "milk"),
            ("పెరుగు", "curd"),
            ("kandi pappu", "toor dal"),
            ("munagakaya", "drumstick"),
            ("eggplant", "brinjal"),
            ("red lentils", "masoor dal"),
            ("gede paalu", "buffalo milk"),
            ("బెల్లం", "jaggery"),
            ("గుడ్లు", "eggs"),
        ],
    )
    def test_local_language_and_synonyms(
        self, shared_engine: SearchEngine, query: str, expected: str
    ) -> None:
        _, detailed = shared_engine.search_detailed(query)
        assert detailed
        assert expected in detailed[0].name.lower()

    def test_dedup_prevents_twin_crowding(
        self, shared_engine: SearchEngine, shared_catalog_df: pd.DataFrame
    ) -> None:
        dedup_map = dict(zip(shared_catalog_df["sku_id"], shared_catalog_df["dedup_key"]))
        for query in ("rice", "bombay rava", "eggs", "cola", "maida"):
            skus = shared_engine.search(query)
            keys = [dedup_map[sku] for sku in skus if dedup_map.get(sku)]
            assert len(keys) == len(set(keys))


class TestBatchSearch:
    """Tests for batch CLI runner and JSONL output contract."""

    def test_missing_input_raises_and_cli_fails(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            run_batch(tmp_path / "missing.txt", tmp_path / "out.jsonl")
        assert batch_main(["-i", str(tmp_path / "missing.txt"), "-o", str(tmp_path / "out.jsonl")]) == 1

    def test_batch_preserves_order_blank_lines_and_valid_skus(
        self, tmp_path: Path, shared_engine: SearchEngine, shared_catalog_df: pd.DataFrame
    ) -> None:
        queries = ["milk", "oil under 200", "दूध", "   ", "xyz123random", "atta 5kg"]
        in_file = tmp_path / "queries.txt"
        out_file = tmp_path / "results.jsonl"
        in_file.write_text("\n".join(queries) + "\n", encoding="utf-8")

        count = run_batch(in_file, out_file, engine=shared_engine)
        assert count == len(queries)

        valid_skus = set(shared_catalog_df["sku_id"])
        lines = out_file.read_text(encoding="utf-8").splitlines()
        assert len(lines) == len(queries)
        rows = [json.loads(line) for line in lines]
        assert [r["query"] for r in rows] == queries
        assert rows[3]["results"] == []
        assert rows[4]["results"] == []
        for row in rows:
            assert len(row["results"]) <= 10
            assert set(row["results"]).issubset(valid_skus)


class TestScaleAndQualityExtras:
    """Bonus checks for 20,000-product scale, Precision@10, and Streamlit UI."""

    def test_scalability_20000_products(self, shared_catalog_df: pd.DataFrame) -> None:
        repeats = (20000 // len(shared_catalog_df)) + 1
        scaled = pd.concat([shared_catalog_df] * repeats, ignore_index=True).iloc[:20000].copy()
        scaled["sku_id"] = [f"SCALE{i:05d}" for i in range(20000)]
        scaled["dedup_key"] = [f"key_{i}" for i in range(20000)]

        t0 = time.perf_counter()
        engine_20k = SearchEngine(scaled)
        build_s = time.perf_counter() - t0
        assert engine_20k.product_count > 18000
        assert build_s < 10.0

        for q in ("milk", "panner", "oil under 200", "godavari milk", "atta 5kg"):
            res = engine_20k.search(q)
            assert 1 <= len(res) <= 10

    def test_evaluation_precision_improves_over_lexical_baseline(
        self, shared_engine: SearchEngine, shared_catalog_df: pd.DataFrame
    ) -> None:
        cases = build_golden_cases(shared_catalog_df)
        lexical = evaluate_search(shared_engine, cases, mode="lexical")
        full = evaluate_search(shared_engine, cases, mode="full")
        assert full.search_success_rate == 1.0
        assert full.precision_at_k > lexical.precision_at_k
        assert full.ndcg_at_k > lexical.ndcg_at_k

    def test_streamlit_app_renders_required_fields(self) -> None:
        at = AppTest.from_file(str(ROOT_DIR / "app.py"), default_timeout=30)
        at.run()
        assert not at.exception
        assert any("Search your grocery catalog" in m.value for m in at.markdown)

        at.text_input[0].set_value("godavari milk").run()
        assert not at.exception
        rendered = "\n".join(m.value for m in at.markdown)
        assert "Godavari Dairy" in rendered
        assert "In stock" in rendered

        at.text_input[0].set_value("fish").run()
        assert not at.exception
        assert any("No matching deliverable products were found" in i.value for i in at.info)
