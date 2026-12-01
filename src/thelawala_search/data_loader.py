"""Dataset loading, validation, and normalization for Thelawala Grocery Search."""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

CATALOG_REQUIRED_COLUMNS: tuple[str, ...] = (
    "sku_id",
    "name",
    "brand",
    "category",
    "size",
    "price",
    "supplier",
    "description",
)

INVENTORY_REQUIRED_COLUMNS: tuple[str, ...] = (
    "sku_id",
    "stock_qty",
    "status",
    "restock_eta",
    "updated_at",
)

PRIVATE_LABEL_BRANDS: frozenset[str] = frozenset({"thela select", "thela fresh"})

_WHITESPACE_RE = re.compile(r"\s+")
_SIZE_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*([a-zA-Z]+)\s*$")

_UNIT_CONVERSIONS: dict[str, tuple[str, float]] = {
    "g": ("g", 1.0),
    "gm": ("g", 1.0),
    "gms": ("g", 1.0),
    "gram": ("g", 1.0),
    "grams": ("g", 1.0),
    "kg": ("g", 1000.0),
    "kgs": ("g", 1000.0),
    "ml": ("ml", 1.0),
    "l": ("ml", 1000.0),
    "ltr": ("ml", 1000.0),
    "litre": ("ml", 1000.0),
    "litres": ("ml", 1000.0),
    "liter": ("ml", 1000.0),
    "liters": ("ml", 1000.0),
    "pc": ("pcs", 1.0),
    "pcs": ("pcs", 1.0),
    "piece": ("pcs", 1.0),
    "pieces": ("pcs", 1.0),
}


def normalize_text(value: object) -> str:
    """Normalize text to lowercase with collapsed single spaces."""
    if value is None:
        return ""
    if isinstance(value, float) and pd.isna(value):
        return ""
    return _WHITESPACE_RE.sub(" ", str(value).strip().lower())


def parse_size(size_text: object) -> tuple[float | None, str | None]:
    """Parse pack size text into canonical (value, unit) using base units g, ml, pcs."""
    if size_text is None:
        return None, None
    if isinstance(size_text, float) and pd.isna(size_text):
        return None, None

    match = _SIZE_RE.match(str(size_text))
    if not match:
        return None, None

    numeric_value = float(match.group(1))
    raw_unit = match.group(2).lower()
    conversion = _UNIT_CONVERSIONS.get(raw_unit)
    if conversion is None or numeric_value <= 0:
        return None, None

    canonical_unit, multiplier = conversion
    return numeric_value * multiplier, canonical_unit


def _read_csv_validated(
    path: Path,
    required_columns: tuple[str, ...],
    dataset_name: str,
) -> pd.DataFrame:
    """Read a CSV file as strings and validate required columns."""
    if not path.exists() or not path.is_file():
        raise FileNotFoundError(f"{dataset_name} file not found: {path}")

    try:
        df = pd.read_csv(path, dtype=str, keep_default_na=False)
    except (pd.errors.EmptyDataError, pd.errors.ParserError, UnicodeDecodeError) as exc:
        raise ValueError(f"Failed to parse {dataset_name} CSV at {path}: {exc}") from exc

    missing = [col for col in required_columns if col not in df.columns]
    if missing:
        raise ValueError(
            f"{dataset_name} CSV at {path} is missing required columns: {missing}"
        )
    return df


def _clean_catalog(df: pd.DataFrame) -> pd.DataFrame:
    """Clean catalog fields, enforce valid prices, and deduplicate SKU IDs."""
    cleaned = df.copy()
    for col in CATALOG_REQUIRED_COLUMNS:
        cleaned[col] = cleaned[col].astype(str).str.strip()

    cleaned = cleaned[(cleaned["sku_id"] != "") & (cleaned["name"] != "")]
    cleaned = cleaned.drop_duplicates(subset=["sku_id"], keep="first")

    cleaned["price"] = pd.to_numeric(cleaned["price"], errors="coerce")
    cleaned = cleaned[cleaned["price"].notna() & (cleaned["price"] > 0)].copy()
    cleaned["price"] = cleaned["price"].astype(float)
    return cleaned


def _clean_inventory(df: pd.DataFrame) -> pd.DataFrame:
    """Clean inventory fields, coerce stock quantities, and deduplicate SKU IDs."""
    cleaned = df.copy()
    for col in INVENTORY_REQUIRED_COLUMNS:
        cleaned[col] = cleaned[col].astype(str).str.strip()

    cleaned = cleaned[cleaned["sku_id"] != ""]
    cleaned = cleaned.drop_duplicates(subset=["sku_id"], keep="first")

    cleaned["status"] = cleaned["status"].str.lower()
    qty = pd.to_numeric(cleaned["stock_qty"], errors="coerce").fillna(0)
    cleaned["stock_qty"] = qty.clip(lower=0).astype(int)
    cleaned["restock_eta"] = cleaned["restock_eta"].replace("", pd.NA)
    cleaned["updated_at"] = cleaned["updated_at"].replace("", pd.NA)
    return cleaned


def _classify_stock(status: object, stock_qty: object) -> tuple[str, bool]:
    """Map raw inventory status and quantity into canonical stock_status and is_in_stock."""
    if not isinstance(status, str) or not status:
        return "unknown", False

    qty = int(stock_qty) if isinstance(stock_qty, (int, float)) and not pd.isna(stock_qty) else 0
    if status == "discontinued":
        return "discontinued", False
    if status in {"in_stock", "active"} and qty > 0:
        return "in_stock", True
    if status in {"out_of_stock", "active"}:
        return "out_of_stock", False
    return "unknown", False


def load_catalog_data(
    catalog_path: Path | str = Path("data/catalog.csv"),
    inventory_path: Path | str = Path("data/inventory.csv"),
) -> pd.DataFrame:
    """Load, validate, join, and normalize catalog and inventory datasets.

    Discontinued products are excluded. Catalog SKUs without an inventory row
    are retained with ``stock_status='unknown'`` and ``is_in_stock=False`` so
    availability is never silently assumed.
    """
    cat_path = Path(catalog_path)
    inv_path = Path(inventory_path)

    raw_catalog = _read_csv_validated(cat_path, CATALOG_REQUIRED_COLUMNS, "catalog")
    raw_inventory = _read_csv_validated(inv_path, INVENTORY_REQUIRED_COLUMNS, "inventory")

    catalog = _clean_catalog(raw_catalog)
    inventory = _clean_inventory(raw_inventory)

    merged = catalog.merge(inventory, on="sku_id", how="left")
    merged["stock_qty"] = (
        pd.to_numeric(merged["stock_qty"], errors="coerce").fillna(0).astype(int)
    )

    classifications = [
        _classify_stock(status, qty)
        for status, qty in zip(merged["status"], merged["stock_qty"])
    ]
    merged["stock_status"] = [item[0] for item in classifications]
    merged["is_in_stock"] = [item[1] for item in classifications]
    merged["restock_eta"] = pd.Series(
        [val if pd.notna(val) else None for val in merged["restock_eta"]],
        index=merged.index,
        dtype=object,
    )
    merged["updated_at"] = pd.Series(
        [val if pd.notna(val) else None for val in merged["updated_at"]],
        index=merged.index,
        dtype=object,
    )

    merged = merged[merged["stock_status"] != "discontinued"].copy()

    parsed_sizes = [parse_size(sz) for sz in merged["size"]]
    merged["size_value"] = [item[0] for item in parsed_sizes]
    merged["size_unit"] = [item[1] for item in parsed_sizes]

    merged["name_norm"] = [normalize_text(v) for v in merged["name"]]
    merged["brand_norm"] = [normalize_text(v) for v in merged["brand"]]
    merged["category_norm"] = [normalize_text(v) for v in merged["category"]]
    merged["description_norm"] = [normalize_text(v) for v in merged["description"]]
    merged["is_private_label"] = merged["brand_norm"].isin(PRIVATE_LABEL_BRANDS)

    return merged.reset_index(drop=True)
