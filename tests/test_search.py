"""Automated tests for Thelawala Grocery Search."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from thelawala_search.data_loader import load_catalog_data, normalize_text, parse_size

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
