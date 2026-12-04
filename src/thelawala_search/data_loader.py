"""Dataset loading, validation, cleaning, and normalization for Thelawala Grocery Search."""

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

# Confirmed catalog spelling/abbreviation defects observed in catalog.csv.
CATALOG_TYPO_FIXES: dict[str, str] = {
    "tonned": "toned",
    "ltremon": "lemon",
    "ltrime": "lime",
    "ltrotion": "lotion",
    "turmaric": "turmeric",
    "choclate": "chocolate",
    "pwdr": "powder",
    "sun flower": "sunflower",
}

_WHITESPACE_RE = re.compile(r"\s+")
_PACK_OF_RE = re.compile(r"\bpack\s+of\s+(\d+(?:\.\d+)?)\b", re.IGNORECASE)
_SIZE_RE = re.compile(
    r"\b(\d+(?:\.\d+)?)\s*(kg|kgs|g|gm|gms|gram|grams|ml|l|ltr|ltrs|litre|litres|liter|liters|pc|pcs|piece|pieces|nos)\b",
    re.IGNORECASE,
)
_NEW_TAG_RE = re.compile(r"\(\s*new\s*\)", re.IGNORECASE)
_PAREN_RE = re.compile(r"\([^)]*\)")
_PUNCT_CLEAN_RE = re.compile(r"[^\w\s&.-]", re.UNICODE)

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
    "ltrs": ("ml", 1000.0),
    "litre": ("ml", 1000.0),
    "litres": ("ml", 1000.0),
    "liter": ("ml", 1000.0),
    "liters": ("ml", 1000.0),
    "pc": ("pcs", 1.0),
    "pcs": ("pcs", 1.0),
    "piece": ("pcs", 1.0),
    "pieces": ("pcs", 1.0),
    "nos": ("pcs", 1.0),
}


def normalize_text(value: object) -> str:
    """Normalize text to lowercase with collapsed single spaces."""
    if value is None:
        return ""
    if isinstance(value, float) and pd.isna(value):
        return ""
    return _WHITESPACE_RE.sub(" ", str(value).strip().lower())


def clean_catalog_text(value: object) -> str:
    """Normalize catalog text and repair known supplier spelling defects."""
    text = normalize_text(value)
    if not text:
        return ""
    for wrong, right in CATALOG_TYPO_FIXES.items():
        text = re.sub(rf"(?<!\w){re.escape(wrong)}(?!\w)", right, text)
    text = _PUNCT_CLEAN_RE.sub(" ", text)
    return _WHITESPACE_RE.sub(" ", text).strip()


def parse_size(size_text: object) -> tuple[float | None, str | None]:
    """Parse pack size text into canonical (value, unit) using base units g, ml, pcs."""
    if size_text is None:
        return None, None
    if isinstance(size_text, float) and pd.isna(size_text):
        return None, None

    raw = str(size_text).strip()
    if not raw:
        return None, None

    pack_match = _PACK_OF_RE.search(raw)
    if pack_match:
        qty = float(pack_match.group(1))
        return (qty, "pcs") if qty > 0 else (None, None)

    match = _SIZE_RE.search(raw)
    if not match:
        return None, None

    numeric_value = float(match.group(1))
    raw_unit = match.group(2).lower()
    conversion = _UNIT_CONVERSIONS.get(raw_unit)
    if conversion is None or numeric_value <= 0:
        return None, None

    canonical_unit, multiplier = conversion
    return numeric_value * multiplier, canonical_unit


def normalize_price_rupees(
    raw_price: float,
    supplier: str,
    category: str,
) -> float:
    """Convert supplier price values into canonical INR (rupees).

    - ``metro_feed`` stores all prices in paise (divide by 100).
    - ``Fruits & Vegetables`` contains 100x entry outliers (e.g. Apples at 22264,
      Lemons at 1012) while normal produce prices are <= 200 INR.
    """
    sup = supplier.strip().lower()
    cat = category.strip()
    if sup == "metro_feed":
        return round(float(raw_price) / 100.0, 2)
    if cat == "Fruits & Vegetables" and raw_price >= 500.0:
        return round(float(raw_price) / 100.0, 2)
    return round(float(raw_price), 2)


def _canonical_dedup_name(name: str) -> str:
    """Strip '(New)', parenthetical tags, and extra spaces to detect twin SKUs."""
    cleaned = _NEW_TAG_RE.sub(" ", name.lower())
    cleaned = _PAREN_RE.sub(" ", cleaned)
    cleaned = _PUNCT_CLEAN_RE.sub(" ", cleaned)
    return _WHITESPACE_RE.sub(" ", cleaned).strip()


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
    """Clean catalog fields, normalize supplier prices, and deduplicate SKU IDs."""
    cleaned = df.copy()
    for col in CATALOG_REQUIRED_COLUMNS:
        cleaned[col] = cleaned[col].astype(str).str.strip()

    cleaned = cleaned[(cleaned["sku_id"] != "") & (cleaned["name"] != "")]
    cleaned = cleaned.drop_duplicates(subset=["sku_id"], keep="first")

    cleaned["raw_price"] = pd.to_numeric(cleaned["price"], errors="coerce")
    cleaned = cleaned[cleaned["raw_price"].notna() & (cleaned["raw_price"] > 0)].copy()
    cleaned["raw_price"] = cleaned["raw_price"].astype(float)
    cleaned["price"] = [
        normalize_price_rupees(p, sup, cat)
        for p, sup, cat in zip(cleaned["raw_price"], cleaned["supplier"], cleaned["category"])
    ]
    return cleaned


def _clean_inventory(df: pd.DataFrame) -> pd.DataFrame:
    """Clean inventory fields, keep latest update per SKU, and coerce stock_qty."""
    cleaned = df.copy()
    for col in INVENTORY_REQUIRED_COLUMNS:
        cleaned[col] = cleaned[col].astype(str).str.strip()

    cleaned = cleaned[cleaned["sku_id"] != ""]
    if "updated_at" in cleaned.columns:
        cleaned = cleaned.sort_values("updated_at")
    cleaned = cleaned.drop_duplicates(subset=["sku_id"], keep="last")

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

    - Discontinued products are excluded (B6).
    - Catalog SKUs without an inventory row retain ``stock_status='unknown'``,
      ``inventory_known=False``, and ``is_in_stock=False`` so availability is
      never assumed silently.
    """
    cat_path = Path(catalog_path)
    inv_path = Path(inventory_path)

    raw_catalog = _read_csv_validated(cat_path, CATALOG_REQUIRED_COLUMNS, "catalog")
    raw_inventory = _read_csv_validated(inv_path, INVENTORY_REQUIRED_COLUMNS, "inventory")

    catalog = _clean_catalog(raw_catalog)
    inventory = _clean_inventory(raw_inventory)

    merged = catalog.merge(inventory, on="sku_id", how="left", indicator=True)
    merged["inventory_known"] = merged["_merge"].eq("both")
    merged = merged.drop(columns=["_merge"])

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

    merged["name_norm"] = [clean_catalog_text(v) for v in merged["name"]]
    merged["brand_norm"] = [normalize_text(v) for v in merged["brand"]]
    merged["category_norm"] = [normalize_text(v) for v in merged["category"]]
    merged["description_norm"] = [clean_catalog_text(v) for v in merged["description"]]
    merged["is_private_label"] = merged["brand_norm"].isin(PRIVATE_LABEL_BRANDS)
    merged["dedup_key"] = [
        f"{_canonical_dedup_name(name)}|{brand}|{val or ''}|{unit or ''}"
        for name, brand, val, unit in zip(
            merged["name_norm"],
            merged["brand_norm"],
            merged["size_value"],
            merged["size_unit"],
        )
    ]

    return merged.reset_index(drop=True)
