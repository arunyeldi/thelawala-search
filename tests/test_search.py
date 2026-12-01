"""Automated tests for Thelawala Grocery Search."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from thelawala_search.data_loader import load_catalog_data, normalize_text, parse_size
from thelawala_search.log_signals import load_search_log_signals
from thelawala_search.query_parser import parse_query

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


