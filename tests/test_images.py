"""Tests for product image enrichment, SKU mapping, fallbacks, and UI rendering."""

from __future__ import annotations

import io
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pandas as pd
import pytest
from PIL import Image
from streamlit.testing.v1 import AppTest

_SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from thelawala_search.image_enrichment import (
    ensure_fallback_svgs,
    fallback_relative_path,
    normalize_to_studio_webp,
    score_product_match,
)
from thelawala_search.image_mapper import (
    ImageMapper,
    ProductImageRecord,
    load_image_mapper,
)
from thelawala_search.product_svgs import ensure_product_svgs


def _write_dummy_webp(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Minimal non-empty bytes for path/file validation tests
    path.write_bytes(b"RIFF\x00\x00\x00\x00WEBPVP8 ")


class TestProductIdentityMatching:
    def test_exact_brand_name_and_size_verifies(self) -> None:
        conf, status = score_product_match(
            catalog_name="Milk",
            catalog_brand="Amul",
            catalog_size="500 ml",
            catalog_category="Dairy",
            candidate_name="Amul Taaza Toned Milk",
            candidate_brand="Amul",
            candidate_size="500 ml",
            candidate_categories="Dairy, Milks",
        )
        assert status == "verified"
        assert conf >= 0.85

    def test_private_label_always_falls_back(self) -> None:
        conf, status = score_product_match(
            catalog_name="Buffalo Milk",
            catalog_brand="Thela Fresh",
            catalog_size="500 ml",
            catalog_category="Dairy",
            candidate_name="Buffalo Milk",
            candidate_brand="Thela Fresh",
            candidate_size="500 ml",
        )
        assert status == "fallback"
        assert conf == 0.0

    def test_brand_product_mismatch_rejected(self) -> None:
        conf, status = score_product_match(
            catalog_name="Tea",
            catalog_brand="Nescafe",
            catalog_size="250 g",
            catalog_category="Beverages",
            candidate_name="Nescafe Classic Instant Coffee",
            candidate_brand="Nescafe",
            candidate_size="200 g",
        )
        assert status == "fallback"
        assert conf < 0.6

    def test_premium_vs_regular_variant_isolation(self) -> None:
        conf, status = score_product_match(
            catalog_name="Wheat Atta Premium",
            catalog_brand="Aashirvaad",
            catalog_size="5 kg",
            catalog_category="Staples",
            candidate_name="Aashirvaad Wheat Atta",
            candidate_brand="Aashirvaad",
            candidate_size="5 kg",
            candidate_categories="Staples, Flour",
        )
        assert status == "needs_review"
        assert conf >= 0.6

    def test_pack_size_mismatch_cannot_auto_verify(self) -> None:
        _, status_diff_size = score_product_match(
            catalog_name="Toned Milk",
            catalog_brand="Heritage",
            catalog_size="1 L",
            catalog_category="Dairy",
            candidate_name="Heritage Toned Milk",
            candidate_brand="Heritage",
            candidate_size="500 ml",
            candidate_categories="Dairy, Milks",
        )
        assert status_diff_size == "needs_review"

        _, status_missing_size = score_product_match(
            catalog_name="Toned Milk",
            catalog_brand="Heritage",
            catalog_size="1 L",
            catalog_category="Dairy",
            candidate_name="Heritage Toned Milk",
            candidate_brand="Heritage",
            candidate_size="",
            candidate_categories="Dairy, Milks",
        )
        assert status_missing_size == "needs_review"

    def test_normalize_to_studio_webp_produces_1000x1000_and_rejects_low_res(
        self, tmp_path: Path
    ) -> None:
        def _png_bytes(w: int, h: int) -> bytes:
            buf = io.BytesIO()
            Image.new("RGB", (w, h), (180, 60, 40)).save(buf, format="PNG")
            return buf.getvalue()

        low_dest = tmp_path / "low.webp"
        assert normalize_to_studio_webp(_png_bytes(150, 200), low_dest) is False
        assert not low_dest.exists()

        med_dest = tmp_path / "med.webp"
        assert normalize_to_studio_webp(_png_bytes(600, 800), med_dest) is True
        with Image.open(med_dest) as im:
            assert im.format == "WEBP"
            assert im.size == (1000, 1000)
            assert all(ch >= 245 for ch in im.getpixel((5, 5)))

        hi_dest = tmp_path / "hi.webp"
        assert normalize_to_studio_webp(_png_bytes(1600, 1200), hi_dest) is True
        with Image.open(hi_dest) as im:
            assert im.format == "WEBP"
            assert im.size == (1000, 1000)


class TestImageMapper:
    def test_verified_sku_resolves_to_local_asset(self, tmp_path: Path) -> None:
        ensure_fallback_svgs(tmp_path)
        prod_img = tmp_path / "assets" / "images" / "products" / "amul_milk.webp"
        _write_dummy_webp(prod_img)

        manifest = tmp_path / "data" / "product_images.csv"
        manifest.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(
            [
                {
                    "sku_id": "SKU0001",
                    "image_url": "https://example.com/amul.jpg",
                    "image_path": "assets/images/products/amul_milk.webp",
                    "image_source": "open_food_facts",
                    "image_status": "verified",
                    "match_confidence": 0.96,
                    "verified": True,
                    "license": "CC-BY-SA-3.0",
                }
            ]
        ).to_csv(manifest, index=False)

        mapper = load_image_mapper(manifest, base_dir=tmp_path)
        resolved = mapper.resolve("SKU0001", "Dairy")

        assert resolved.verified is True
        assert resolved.is_fallback is False
        assert resolved.image_status == "verified"
        assert resolved.data_uri is not None
        assert resolved.data_uri.startswith("data:image/webp;base64,")

    def test_missing_image_record_and_unknown_sku_use_fallback(self, tmp_path: Path) -> None:
        ensure_fallback_svgs(tmp_path)
        manifest = tmp_path / "data" / "product_images.csv"
        manifest.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(
            [
                {
                    "sku_id": "SKU0002",
                    "image_url": "",
                    "image_path": "",
                    "image_source": "category_fallback",
                    "image_status": "missing",
                    "match_confidence": 0.0,
                    "verified": False,
                }
            ]
        ).to_csv(manifest, index=False)

        mapper = load_image_mapper(manifest, base_dir=tmp_path)

        res_missing = mapper.resolve("SKU0002", "Dairy")
        assert res_missing.verified is False
        assert res_missing.is_fallback is True
        assert res_missing.relative_path == fallback_relative_path("Dairy")
        assert res_missing.data_uri is not None
        assert res_missing.data_uri.startswith("data:image/svg+xml;base64,")

        res_unknown = mapper.resolve("SKU9999", "UnknownCategory")
        assert res_unknown.verified is False
        assert res_unknown.is_fallback is True
        assert res_unknown.image_status == "missing"
        assert res_unknown.relative_path == "assets/images/fallbacks/default.svg"
        assert res_unknown.data_uri is not None

    @pytest.mark.parametrize(
        "bad_path",
        [
            "../secret.webp",
            "assets/images/../../etc/passwd",
            "/abs/path/image.webp",
            "C:/Windows/System32/img.webp",
            "assets/images/products/does_not_exist.webp",
            "assets/images/products/script.exe",
        ],
    )
    def test_invalid_or_traversal_paths_fall_back_safely(
        self, tmp_path: Path, bad_path: str
    ) -> None:
        ensure_fallback_svgs(tmp_path)
        records = {
            "SKU0010": ProductImageRecord(
                sku_id="SKU0010",
                image_url="",
                image_path=bad_path,
                image_source="test",
                image_status="verified",
                match_confidence=0.99,
                verified=True,
            )
        }
        mapper = ImageMapper(records=records, base_dir=tmp_path)
        resolved = mapper.resolve("SKU0010", "Staples")

        assert resolved.verified is False
        assert resolved.is_fallback is True
        assert resolved.image_status == "missing"
        assert resolved.relative_path == "assets/images/fallbacks/staples.svg"

    def test_duplicate_sku_prefers_verified_record(self, tmp_path: Path) -> None:
        ensure_fallback_svgs(tmp_path)
        prod_img = tmp_path / "assets" / "images" / "products" / "dup.webp"
        _write_dummy_webp(prod_img)

        manifest = tmp_path / "data" / "product_images.csv"
        manifest.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(
            [
                {
                    "sku_id": "SKU0050",
                    "image_url": "",
                    "image_path": "",
                    "image_source": "category_fallback",
                    "image_status": "fallback",
                    "match_confidence": 0.4,
                    "verified": False,
                },
                {
                    "sku_id": "SKU0050",
                    "image_url": "https://example.com/dup.jpg",
                    "image_path": "assets/images/products/dup.webp",
                    "image_source": "open_food_facts",
                    "image_status": "verified",
                    "match_confidence": 0.92,
                    "verified": True,
                },
            ]
        ).to_csv(manifest, index=False)

        mapper = load_image_mapper(manifest, base_dir=tmp_path)
        resolved = mapper.resolve("SKU0050", "Beverages")
        assert mapper.total_records == 1
        assert resolved.verified is True
        assert resolved.is_fallback is False

    def test_missing_manifest_file_degrades_gracefully(self, tmp_path: Path) -> None:
        ensure_fallback_svgs(tmp_path)
        mapper = load_image_mapper(tmp_path / "data" / "does_not_exist.csv", base_dir=tmp_path)
        assert mapper.total_records == 0
        resolved = mapper.resolve("SKU0001", "Dairy")
        assert resolved.is_fallback is True
        assert resolved.data_uri is not None


class TestCatalogImageManifestAndUI:
    def test_all_fallback_svgs_are_valid_xml(self, tmp_path: Path) -> None:
        files = ensure_fallback_svgs(tmp_path)
        assert len(files) >= 11
        for svg_path in files.values():
            ET.fromstring(svg_path.read_text(encoding="utf-8"))

    def test_all_50_product_svgs_are_valid_xml(self, tmp_path: Path) -> None:
        files = ensure_product_svgs(tmp_path)
        assert len(files) == 50
        for svg_path in files.values():
            ET.fromstring(svg_path.read_text(encoding="utf-8"))

    def test_supplied_catalog_skus_all_resolve_to_valid_images(self) -> None:
        root = Path(__file__).resolve().parents[1]
        manifest = root / "data" / "product_images.csv"
        if not manifest.exists():
            pytest.skip("product_images.csv not yet generated")

        catalog = pd.read_csv(root / "data" / "catalog.csv", dtype=str)
        mapper = load_image_mapper(manifest, base_dir=root)
        assert mapper.total_records == len(catalog)

        for _, row in catalog.iterrows():
            resolved = mapper.resolve(row["sku_id"], row["category"])
            assert resolved.data_uri is not None
            assert resolved.image_path is not None and resolved.image_path.exists()

    def test_streamlit_cards_render_product_images(self) -> None:
        app_path = Path(__file__).resolve().parents[1] / "app.py"
        at = AppTest.from_file(app_path, default_timeout=20)
        at.run()
        landing_html = "\n".join(md.value for md in at.markdown)
        assert "tw-landing-banner" in landing_html

        at.text_input[0].set_value("milk")
        at.button[0].click()
        at.run()

        assert not at.exception
        rendered_html = "\n".join(md.value for md in at.markdown)
        assert "tw-card-thumb" in rendered_html
        assert "<img src=\"data:image/" in rendered_html
        assert 'loading="lazy"' in rendered_html
        assert "SKU:" in rendered_html

    def test_streamlit_studio_webp_cards_use_photo_frame_and_alt_text(self) -> None:
        app_path = Path(__file__).resolve().parents[1] / "app.py"
        at = AppTest.from_file(app_path, default_timeout=20)
        at.run()
        at.text_input[0].set_value("brinjal")
        at.button[0].click()
        at.run()

        assert not at.exception
        rendered_html = "\n".join(md.value for md in at.markdown)
        assert "tw-card-thumb-photo" in rendered_html
        assert "<img src=\"data:image/webp;base64," in rendered_html
        assert "product photo" in rendered_html

    def test_all_50_studio_webps_and_full_manifest_coverage(self) -> None:
        from PIL import Image
        import re

        root = Path(__file__).resolve().parents[1]
        studio_dir = root / "assets" / "images" / "studio"
        catalog = pd.read_csv(root / "data" / "catalog.csv", dtype=str)
        expected_slugs = {
            re.sub(
                r"[^a-z0-9]+",
                "_",
                re.sub(r"\s+premium$", "", name.strip().lower()).strip(),
            ).strip("_")
            for name in catalog["name"].dropna()
        }
        assert len(expected_slugs) == 50

        for slug in expected_slugs:
            webp_path = studio_dir / f"{slug}.webp"
            assert webp_path.exists(), f"Missing studio WebP: {webp_path}"
            with Image.open(webp_path) as im:
                assert im.format == "WEBP"
                assert im.size == (1000, 1000)

        mapper = load_image_mapper(root / "data" / "product_images.csv", base_dir=root)
        assert mapper.total_records == len(catalog)
        for _, row in catalog.iterrows():
            resolved = mapper.resolve(row["sku_id"], row["category"])
            assert resolved.relative_path.endswith(".webp"), row["sku_id"]

