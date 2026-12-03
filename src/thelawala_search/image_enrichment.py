"""Offline product image enrichment, identity matching, and fallback generation.

This module runs strictly offline (never during customer search queries) to:
1. Generate lightweight, teal-themed category fallback SVGs under
   ``assets/images/fallbacks/``.
2. Query legitimate, openly licensed product image sources (Open Food Facts)
   for real-world branded SKUs in ``data/catalog.csv``.
3. Score candidate matches across multiple attributes (name, brand, pack size,
   category, variant tokens) and assign ``verified``, ``needs_review``, or
   ``fallback`` status.
4. Cache verified product thumbnails locally as compressed WebP files under
   ``assets/images/products/`` (deduplicated by product asset key) and write
   the SKU manifest ``data/product_images.csv``.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import html
import io
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import pandas as pd
from PIL import Image
from rapidfuzz import fuzz

from thelawala_search.data_loader import PRIVATE_LABEL_BRANDS, normalize_text, parse_size
from thelawala_search.product_svgs import product_svg_relative_path

GENERIC_OR_FICTIONAL_BRANDS: frozenset[str] = PRIVATE_LABEL_BRANDS | frozenset(
    {"farm fresh", "local harvest"}
)

CATEGORY_SLUGS: dict[str, str] = {
    "Dairy": "dairy",
    "Fruits & Vegetables": "fruits_vegetables",
    "Staples": "staples",
    "Pulses": "pulses",
    "Edible Oils": "edible_oils",
    "Spices": "spices",
    "Bakery": "bakery",
    "Personal Care": "personal_care",
    "Household": "household",
    "Beverages": "beverages",
}

_CATEGORY_VISUALS: dict[str, tuple[str, str, str]] = {
    "dairy": ("#0f766e", "#ccfbf1", "Dairy"),
    "fruits_vegetables": ("#15803d", "#dcfce7", "Fresh Produce"),
    "staples": ("#b45309", "#fef3c7", "Staples & Grains"),
    "pulses": ("#9a3412", "#ffedd5", "Pulses & Dals"),
    "edible_oils": ("#a16207", "#fef9c3", "Edible Oils"),
    "spices": ("#b91c1c", "#fee2e2", "Spices & Masala"),
    "bakery": ("#92400e", "#fde68a", "Bakery"),
    "personal_care": ("#0369a1", "#e0f2fe", "Personal Care"),
    "household": ("#4338ca", "#e0e7ff", "Household"),
    "beverages": ("#0d9488", "#ccfbf1", "Beverages"),
    "default": ("#0f766e", "#f1f5f9", "Grocery"),
}

_CATEGORY_PATHS_SVG: dict[str, str] = {
    "dairy": (
        '<rect x="44" y="28" width="32" height="58" rx="5" fill="{fg}" opacity="0.18" stroke="{fg}" stroke-width="2.5"/>'
        '<path d="M48 28 L52 18 H68 L72 28" fill="none" stroke="{fg}" stroke-width="2.5" stroke-linejoin="round"/>'
        '<path d="M44 48 Q60 42 76 48 V81 A5 5 0 0 1 71 86 H49 A5 5 0 0 1 44 81 Z" fill="{fg}" opacity="0.32"/>'
        '<circle cx="60" cy="64" r="7" fill="{fg}" opacity="0.85"/>'
    ),
    "fruits_vegetables": (
        '<path d="M60 32 C42 32 32 48 34 66 C36 80 48 86 60 86 C72 86 84 80 86 66 C88 48 78 32 60 32 Z" fill="{fg}" opacity="0.24" stroke="{fg}" stroke-width="2.5"/>'
        '<path d="M60 32 C60 22 68 18 74 20 C72 26 66 31 60 32 Z" fill="{fg}" opacity="0.85"/>'
        '<path d="M48 52 Q60 44 72 52" fill="none" stroke="{fg}" stroke-width="2.2" stroke-linecap="round"/>'
    ),
    "staples": (
        '<path d="M36 42 H84 L79 84 A5 5 0 0 1 74 88 H46 A5 5 0 0 1 41 84 Z" fill="{fg}" opacity="0.2" stroke="{fg}" stroke-width="2.5"/>'
        '<path d="M44 42 C44 30 76 30 76 42" fill="none" stroke="{fg}" stroke-width="2.5"/>'
        '<ellipse cx="53" cy="62" rx="4" ry="7" transform="rotate(-20 53 62)" fill="{fg}" opacity="0.8"/>'
        '<ellipse cx="67" cy="62" rx="4" ry="7" transform="rotate(20 67 62)" fill="{fg}" opacity="0.8"/>'
        '<ellipse cx="60" cy="72" rx="4" ry="7" fill="{fg}" opacity="0.8"/>'
    ),
    "pulses": (
        '<path d="M32 54 H88 C86 76 74 86 60 86 C46 86 34 76 32 54 Z" fill="{fg}" opacity="0.22" stroke="{fg}" stroke-width="2.5"/>'
        '<circle cx="48" cy="46" r="6" fill="{fg}" opacity="0.75"/>'
        '<circle cx="60" cy="42" r="6.5" fill="{fg}" opacity="0.9"/>'
        '<circle cx="72" cy="46" r="6" fill="{fg}" opacity="0.75"/>'
    ),
    "edible_oils": (
        '<path d="M53 20 H67 V28 L76 40 V82 A5 5 0 0 1 71 87 H49 A5 5 0 0 1 44 82 V40 L53 28 Z" fill="{fg}" opacity="0.2" stroke="{fg}" stroke-width="2.5"/>'
        '<path d="M60 48 C54 57 52 63 52 68 A8 8 0 0 0 68 68 C68 63 66 57 60 48 Z" fill="{fg}" opacity="0.85"/>'
    ),
    "spices": (
        '<path d="M38 36 H82 L76 82 A5 5 0 0 1 71 87 H49 A5 5 0 0 1 44 82 Z" fill="{fg}" opacity="0.2" stroke="{fg}" stroke-width="2.5"/>'
        '<rect x="42" y="26" width="36" height="10" rx="3" fill="{fg}" opacity="0.8"/>'
        '<circle cx="53" cy="60" r="3" fill="{fg}"/>'
        '<circle cx="67" cy="60" r="3" fill="{fg}"/>'
        '<circle cx="60" cy="70" r="3" fill="{fg}"/>'
    ),
    "bakery": (
        '<path d="M34 54 C34 36 86 36 86 54 V80 A5 5 0 0 1 81 85 H39 A5 5 0 0 1 34 80 Z" fill="{fg}" opacity="0.22" stroke="{fg}" stroke-width="2.5"/>'
        '<path d="M46 46 L52 56 M60 44 L60 56 M74 46 L68 56" stroke="{fg}" stroke-width="2.4" stroke-linecap="round"/>'
    ),
    "personal_care": (
        '<rect x="44" y="36" width="32" height="50" rx="6" fill="{fg}" opacity="0.2" stroke="{fg}" stroke-width="2.5"/>'
        '<path d="M55 36 V26 H65 V36 M50 22 H70" fill="none" stroke="{fg}" stroke-width="2.5" stroke-linecap="round"/>'
        '<circle cx="60" cy="61" r="8" fill="{fg}" opacity="0.8"/>'
    ),
    "household": (
        '<path d="M46 34 H70 L76 82 A5 5 0 0 1 71 87 H49 A5 5 0 0 1 44 82 Z" fill="{fg}" opacity="0.2" stroke="{fg}" stroke-width="2.5"/>'
        '<path d="M52 34 V24 H74 L80 28" fill="none" stroke="{fg}" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>'
        '<path d="M53 60 H67 M60 53 V67" stroke="{fg}" stroke-width="2.8" stroke-linecap="round"/>'
    ),
    "beverages": (
        '<path d="M40 36 H74 V74 A10 10 0 0 1 64 84 H50 A10 10 0 0 1 40 74 Z" fill="{fg}" opacity="0.22" stroke="{fg}" stroke-width="2.5"/>'
        '<path d="M74 44 H82 A6 6 0 0 1 88 50 V58 A6 6 0 0 1 82 64 H74" fill="none" stroke="{fg}" stroke-width="2.5"/>'
        '<path d="M50 24 Q53 19 50 15 M62 24 Q65 19 62 15" fill="none" stroke="{fg}" stroke-width="2" stroke-linecap="round"/>'
    ),
    "default": (
        '<rect x="38" y="34" width="44" height="50" rx="8" fill="{fg}" opacity="0.2" stroke="{fg}" stroke-width="2.5"/>'
        '<path d="M50 34 C50 22 70 22 70 34" fill="none" stroke="{fg}" stroke-width="2.5"/>'
    ),
}

MANIFEST_COLUMNS: tuple[str, ...] = (
    "sku_id",
    "image_url",
    "image_path",
    "image_source",
    "image_status",
    "match_confidence",
    "verified",
    "license",
)

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_USER_AGENT = "ThelawalaGrocerySearch/1.0 (https://github.com/thelawala-search; educational-catalog-enrichment)"


def category_to_slug(category: str) -> str:
    """Return a safe filename slug for a product category."""
    return CATEGORY_SLUGS.get(category, "default")


def fallback_relative_path(category: str) -> str:
    """Return the relative asset path for a category's fallback SVG."""
    slug = category_to_slug(category)
    return f"assets/images/fallbacks/{slug}.svg"


def ensure_fallback_svgs(base_dir: Path) -> dict[str, Path]:
    """Create crisp, lightweight teal-aligned category fallback SVGs."""
    fallbacks_dir = base_dir / "assets" / "images" / "fallbacks"
    fallbacks_dir.mkdir(parents=True, exist_ok=True)
    created: dict[str, Path] = {}

    for slug, (fg, bg, label) in _CATEGORY_VISUALS.items():
        safe_label = html.escape(label, quote=True)
        svg_body = _CATEGORY_PATHS_SVG.get(slug, _CATEGORY_PATHS_SVG["default"]).format(fg=fg)
        svg_content = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120" '
            f'role="img" aria-label="{safe_label}">\n'
            f'  <defs>\n'
            f'    <linearGradient id="bg-{slug}" x1="0" y1="0" x2="1" y2="1">\n'
            f'      <stop offset="0%" stop-color="{bg}"/>\n'
            f'      <stop offset="100%" stop-color="#ffffff"/>\n'
            f'    </linearGradient>\n'
            f'  </defs>\n'
            f'  <rect width="120" height="120" rx="16" fill="url(#bg-{slug})"/>\n'
            f'  {svg_body}\n'
            f'  <text x="60" y="106" text-anchor="middle" font-family="system-ui, -apple-system, sans-serif" '
            f'font-size="9.5" font-weight="600" fill="{fg}">{safe_label}</text>\n'
            f'</svg>\n'
        )
        out_path = fallbacks_dir / f"{slug}.svg"
        out_path.write_text(svg_content, encoding="utf-8")
        created[slug] = out_path

    return created


def score_product_match(
    catalog_name: str,
    catalog_brand: str,
    catalog_size: str,
    catalog_category: str,
    candidate_name: str,
    candidate_brand: str,
    candidate_size: str = "",
    candidate_categories: str = "",
) -> tuple[float, str]:
    """Score multi-attribute product identity match between catalog SKU and candidate.

    Returns ``(confidence, status)`` where status is ``verified``, ``needs_review``,
    or ``fallback``.
    """
    c_brand = normalize_text(catalog_brand)
    cand_brand = normalize_text(candidate_brand)
    c_name = normalize_text(catalog_name)
    cand_name = normalize_text(candidate_name)

    if not c_brand or not cand_brand or not c_name or not cand_name:
        return 0.0, "fallback"

    # Reject synthetic/private-label brands immediately
    if c_brand in GENERIC_OR_FICTIONAL_BRANDS:
        return 0.0, "fallback"

    # Brand must match strongly (exact token containment or >= 88 fuzzy ratio)
    brand_tokens = set(_TOKEN_RE.findall(c_brand))
    cand_brand_tokens = set(_TOKEN_RE.findall(cand_brand))
    brand_exact = brand_tokens.issubset(cand_brand_tokens) or cand_brand_tokens.issubset(brand_tokens)
    brand_ratio = fuzz.token_set_ratio(c_brand, cand_brand) / 100.0
    if not brand_exact and brand_ratio < 0.88:
        return round(0.25 * brand_ratio, 3), "fallback"
    brand_score = 1.0 if brand_exact else brand_ratio

    # Product name similarity + key variant token check
    c_is_premium = "premium" in c_name.split()
    cand_is_premium = "premium" in cand_name.split()
    c_name_clean = re.sub(r"\bpremium\b", "", c_name).strip()
    name_tokens = set(_TOKEN_RE.findall(c_name_clean))
    cand_name_tokens = set(_TOKEN_RE.findall(cand_name))
    if not name_tokens:
        return 0.0, "fallback"

    overlap = len(name_tokens & cand_name_tokens) / len(name_tokens)
    name_ratio = fuzz.token_set_ratio(c_name_clean, cand_name) / 100.0
    name_score = 0.65 * overlap + 0.35 * name_ratio

    # Guard against category/product-type mismatches (e.g. "Tea" vs "Coffee", "Milk" vs "Chocolate")
    if overlap < 0.5:
        return round(0.4 * name_score, 3), "fallback"

    # Pack size compatibility (strict for verified status)
    c_val, c_unit = parse_size(catalog_size)
    cand_val, cand_unit = parse_size(candidate_size)
    size_exact = False
    if c_val and c_unit and cand_val and cand_unit:
        if c_unit != cand_unit:
            size_score = 0.2
        else:
            rel_diff = abs(c_val - cand_val) / max(c_val, cand_val)
            if rel_diff <= 0.10:
                size_score = 1.0
                size_exact = True
            elif rel_diff <= 0.30:
                size_score = 0.70
            else:
                size_score = 0.40
    elif c_val and c_unit:
        # Candidate lacks structured size -> cannot auto-verify pack size
        size_score = 0.60
    else:
        size_score = 0.80
        size_exact = True

    # Category hint check
    cat_score = 0.8
    if candidate_categories:
        cat_norm = normalize_text(candidate_categories)
        cat_tokens = set(_TOKEN_RE.findall(normalize_text(catalog_category)))
        if any(tok in cat_norm for tok in cat_tokens if len(tok) > 3):
            cat_score = 1.0

    confidence = round(
        0.40 * brand_score + 0.35 * name_score + 0.15 * size_score + 0.10 * cat_score,
        3,
    )

    variant_matches = c_is_premium == cand_is_premium
    if confidence >= 0.85 and brand_score >= 0.88 and overlap >= 0.75 and size_exact and variant_matches:
        return confidence, "verified"
    if confidence >= 0.60 and brand_score >= 0.88 and overlap >= 0.5:
        return confidence, "needs_review"
    return confidence, "fallback"


def _normalize_off_brands(raw_brands: Any) -> str:
    """Normalize Open Food Facts brands (string or list of prefixed tags)."""
    if isinstance(raw_brands, list):
        parts = [re.sub(r"^[a-z]{2}:", "", str(b)).replace("-", " ") for b in raw_brands]
        return " ".join(p for p in parts if p).strip()
    return re.sub(r"^[a-z]{2}:", "", str(raw_brands or "")).replace("-", " ").strip()


def _search_open_food_facts(brand: str, name: str, timeout: float = 20.0) -> list[dict[str, Any]]:
    """Query Open Food Facts Search-a-licious API for candidate products."""
    clean_name = re.sub(r"\bPremium\b", "", name, flags=re.IGNORECASE).strip()
    query = f"{brand} {clean_name}".strip()
    fields = "product_name,brands,brands_tags,quantity,categories,image_front_small_url,image_front_url,image_url,code"

    params = urllib.parse.urlencode(
        {"q": query, "page_size": 10, "fields": fields}
    )
    url = f"https://search.openfoodfacts.org/search?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    hits = payload.get("hits", [])
    if not isinstance(hits, list):
        return []
    normalized: list[dict[str, Any]] = []
    for hit in hits:
        if not isinstance(hit, dict):
            continue
        item = dict(hit)
        item["brands"] = _normalize_off_brands(
            hit.get("brands") or hit.get("brands_tags") or ""
        )
        if not item.get("image_front_url") and hit.get("image_url"):
            item["image_front_url"] = hit["image_url"]
        normalized.append(item)
    return normalized


_STUDIO_CANVAS_SIZE = 1000
_STUDIO_MAX_INNER = 900
_MIN_SOURCE_DIM = 400
_STUDIO_BG_RGB: tuple[int, int, int] = (248, 250, 252)  # #F8FAFC


def normalize_to_studio_webp(
    image_bytes: bytes,
    dest_path: Path,
    canvas_size: int = _STUDIO_CANVAS_SIZE,
    max_inner: int = _STUDIO_MAX_INNER,
    min_source_dim: int = _MIN_SOURCE_DIM,
    quality: int = 88,
) -> bool:
    """Normalize a product photo onto a 1000x1000 1:1 light studio WebP canvas.

    Rejects low-resolution sources (< ``min_source_dim`` on longest edge) rather
    than artificially upscaling them. Larger images are scaled down cleanly to fit
    within ``max_inner`` and centered on a ``#F8FAFC`` background.
    """
    if not image_bytes or len(image_bytes) > 15 * 1024 * 1024:
        return False
    with Image.open(io.BytesIO(image_bytes)) as src:
        w, h = src.size
        if max(w, h) < min_source_dim:
            return False
        rgba = src.convert("RGBA")
        if max(w, h) > max_inner:
            rgba.thumbnail((max_inner, max_inner), Image.Resampling.LANCZOS)
        canvas = Image.new("RGB", (canvas_size, canvas_size), _STUDIO_BG_RGB)
        offset_x = (canvas_size - rgba.width) // 2
        offset_y = (canvas_size - rgba.height) // 2
        canvas.paste(rgba, (offset_x, offset_y), mask=rgba.split()[3])
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        canvas.save(dest_path, format="WEBP", quality=quality, method=4)
    return dest_path.exists() and dest_path.stat().st_size > 0


def _download_and_compress_thumbnail(
    image_url: str,
    dest_path: Path,
    timeout: float = 15.0,
) -> bool:
    """Download a product image URL and normalize it to a 1000x1000 studio WebP."""
    req = urllib.request.Request(image_url, headers={"User-Agent": _USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read()
    return normalize_to_studio_webp(data, dest_path)


def enrich_catalog_images(
    base_dir: Path,
    catalog_path: Path | None = None,
    manifest_path: Path | None = None,
    fetch_remote: bool = True,
    max_queries: int | None = None,
    request_delay: float = 0.25,
) -> pd.DataFrame:
    """Run offline image enrichment and write ``data/product_images.csv``."""
    cat_path = catalog_path or (base_dir / "data" / "catalog.csv")
    out_manifest = manifest_path or (base_dir / "data" / "product_images.csv")
    products_dir = base_dir / "assets" / "images" / "products"
    products_dir.mkdir(parents=True, exist_ok=True)
    ensure_fallback_svgs(base_dir)

    catalog = pd.read_csv(cat_path, dtype=str, keep_default_na=False)
    # Deduplicate remote lookups by (brand, clean_name) and fetch concurrently
    brand_name_cache: dict[tuple[str, str], list[dict[str, Any]]] = {}
    asset_cache: dict[str, str] = {}

    if fetch_remote:
        unique_lookups: dict[tuple[str, str], tuple[str, str]] = {}
        for _, row in catalog.iterrows():
            b = row["brand"].strip()
            n = row["name"].strip()
            b_norm = normalize_text(b)
            if b_norm in GENERIC_OR_FICTIONAL_BRANDS:
                continue
            clean_n = re.sub(r"\bpremium\b", "", normalize_text(n)).strip()
            key = (b_norm, clean_n)
            if key not in unique_lookups:
                unique_lookups[key] = (b, n)
                if max_queries is not None and len(unique_lookups) >= max_queries:
                    break

        def _fetch_one(item: tuple[tuple[str, str], tuple[str, str]]) -> tuple[tuple[str, str], list[dict[str, Any]]]:
            k, (b_raw, n_raw) = item
            try:
                return k, _search_open_food_facts(b_raw, n_raw, timeout=20.0)
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
                return k, []

        total_lookups = len(unique_lookups)
        with ThreadPoolExecutor(max_workers=8) as pool:
            futures = [pool.submit(_fetch_one, item) for item in unique_lookups.items()]
            for idx, fut in enumerate(as_completed(futures), start=1):
                k, res = fut.result()
                brand_name_cache[k] = res
                if idx % 25 == 0 or idx == total_lookups:
                    print(f"[enrichment] queried {idx}/{total_lookups}", flush=True)

    rows: list[dict[str, Any]] = []

    for _, row in catalog.iterrows():
        sku_id = row["sku_id"].strip()
        name = row["name"].strip()
        brand = row["brand"].strip()
        category = row["category"].strip()
        size = row["size"].strip()

        fb_path = product_svg_relative_path(name) or fallback_relative_path(category)
        brand_norm = normalize_text(brand)

        if brand_norm in GENERIC_OR_FICTIONAL_BRANDS or not fetch_remote:
            rows.append(
                {
                    "sku_id": sku_id,
                    "image_url": "",
                    "image_path": fb_path,
                    "image_source": "category_fallback",
                    "image_status": "fallback",
                    "match_confidence": 1.0,
                    "verified": False,
                    "license": "internal-svg",
                }
            )
            continue

        clean_name_norm = re.sub(r"\bpremium\b", "", normalize_text(name)).strip()
        lookup_key = (brand_norm, clean_name_norm)
        candidates = brand_name_cache.get(lookup_key, [])
        best_conf = 0.0
        best_status = "fallback"
        best_cand: dict[str, Any] | None = None

        for cand in candidates:
            img_url = (cand.get("image_front_url") or cand.get("image_front_small_url") or "").strip()
            if not img_url:
                continue
            conf, status = score_product_match(
                catalog_name=name,
                catalog_brand=brand,
                catalog_size=size,
                catalog_category=category,
                candidate_name=str(cand.get("product_name", "")),
                candidate_brand=str(cand.get("brands", "")),
                candidate_size=str(cand.get("quantity", "")),
                candidate_categories=str(cand.get("categories", "")),
            )
            if conf > best_conf:
                best_conf = conf
                best_status = status
                best_cand = cand

        if best_cand is not None and best_status == "verified":
            img_url = (best_cand.get("image_front_url") or best_cand.get("image_url") or "").strip()
            if not img_url:
                img_url = (best_cand.get("image_front_small_url") or "").strip()
            asset_key = hashlib.sha1(img_url.encode("utf-8")).hexdigest()[:12]
            rel_path = f"assets/images/products/{asset_key}.webp"
            abs_path = base_dir / rel_path

            if asset_key not in asset_cache:
                already_studio = False
                if abs_path.exists():
                    try:
                        with Image.open(abs_path) as existing_im:
                            already_studio = existing_im.size == (_STUDIO_CANVAS_SIZE, _STUDIO_CANVAS_SIZE)
                    except OSError:
                        already_studio = False
                try:
                    ok = already_studio or _download_and_compress_thumbnail(img_url, abs_path)
                except (urllib.error.URLError, TimeoutError, OSError, ValueError):
                    ok = False
                asset_cache[asset_key] = rel_path if ok else ""

            cached_rel = asset_cache[asset_key]
            if cached_rel:
                rows.append(
                    {
                        "sku_id": sku_id,
                        "image_url": img_url,
                        "image_path": cached_rel,
                        "image_source": "open_food_facts",
                        "image_status": "verified",
                        "match_confidence": best_conf,
                        "verified": True,
                        "license": "CC-BY-SA-3.0 / ODbL (Open Food Facts)",
                    }
                )
                continue

        if best_cand is not None and best_status == "needs_review":
            img_url = (best_cand.get("image_front_url") or best_cand.get("image_front_small_url") or "").strip()
            rows.append(
                {
                    "sku_id": sku_id,
                    "image_url": img_url,
                    "image_path": fb_path,
                    "image_source": "open_food_facts",
                    "image_status": "needs_review",
                    "match_confidence": best_conf,
                    "verified": False,
                    "license": "CC-BY-SA-3.0 / ODbL (Open Food Facts)",
                }
            )
            continue

        rows.append(
            {
                "sku_id": sku_id,
                "image_url": "",
                "image_path": fb_path,
                "image_source": "category_fallback",
                "image_status": "fallback",
                "match_confidence": best_conf,
                "verified": False,
                "license": "internal-svg",
            }
        )

    manifest_df = pd.DataFrame(rows, columns=MANIFEST_COLUMNS)
    out_manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest_df.to_csv(out_manifest, index=False, quoting=csv.QUOTE_MINIMAL)
    return manifest_df


def main() -> None:
    parser = argparse.ArgumentParser(description="Enrich catalog SKUs with verified product images.")
    parser.add_argument("--no-remote", action="store_true", help="Generate fallbacks only without remote API queries.")
    parser.add_argument("--max-queries", type=int, default=None, help="Cap remote Open Food Facts API queries.")
    args = parser.parse_args()

    base_dir = Path(__file__).resolve().parents[2]
    df = enrich_catalog_images(
        base_dir=base_dir,
        fetch_remote=not args.no_remote,
        max_queries=args.max_queries,
    )
    print(df["image_status"].value_counts().to_dict())


if __name__ == "__main__":
    main()
