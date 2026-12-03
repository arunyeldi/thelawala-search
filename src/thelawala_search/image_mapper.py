"""Runtime SKU-based image mapping and safe fallback resolution.

Decouples image lookup from the search engine: loads ``data/product_images.csv``
once into an O(1) dictionary keyed by ``sku_id``, validates safe local paths,
and guarantees every product resolves to either a verified product image or a
category-based fallback SVG.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from thelawala_search.image_enrichment import fallback_relative_path

SUPPORTED_IMAGE_EXTENSIONS: frozenset[str] = frozenset(
    {".webp", ".png", ".jpg", ".jpeg", ".svg"}
)

_MIME_TYPES: dict[str, str] = {
    ".webp": "image/webp",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".svg": "image/svg+xml",
}

_VALID_STATUSES: frozenset[str] = frozenset(
    {"verified", "needs_review", "fallback", "missing"}
)


@dataclass(frozen=True, slots=True)
class ProductImageRecord:
    """Metadata record for a single SKU from the image manifest."""

    sku_id: str
    image_url: str
    image_path: str
    image_source: str
    image_status: str
    match_confidence: float
    verified: bool
    license: str = ""


@dataclass(frozen=True, slots=True)
class ResolvedProductImage:
    """Resolved display image ready for frontend rendering."""

    sku_id: str
    image_path: Path | None
    relative_path: str
    image_status: str
    image_source: str
    verified: bool
    is_fallback: bool
    data_uri: str | None


def _parse_bool(value: object) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"true", "1", "yes"}


def _parse_confidence(value: object) -> float:
    try:
        conf = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, min(1.0, conf))


def _is_safe_asset_path(base_dir: Path, rel_path: str) -> Path | None:
    """Validate that ``rel_path`` is a safe, existing image inside ``base_dir/assets/images``."""
    cleaned = rel_path.strip().replace("\\", "/")
    if not cleaned or cleaned.startswith("/") or ".." in Path(cleaned).parts:
        return None
    # Reject Windows drive-letter paths like C:/...
    if len(cleaned) >= 2 and cleaned[1] == ":":
        return None

    assets_root = (base_dir / "assets" / "images").resolve()
    candidate = (base_dir / cleaned).resolve()
    try:
        candidate.relative_to(assets_root)
    except ValueError:
        return None

    if candidate.suffix.lower() not in SUPPORTED_IMAGE_EXTENSIONS:
        return None
    if not candidate.exists() or not candidate.is_file():
        return None
    if candidate.stat().st_size <= 0:
        return None
    return candidate


class ImageMapper:
    """In-memory SKU-to-image resolver with path validation and fallback caching."""

    def __init__(
        self,
        records: dict[str, ProductImageRecord],
        base_dir: Path,
    ) -> None:
        self._records = records
        self._base_dir = base_dir
        self._uri_cache: dict[Path, str] = {}

    @property
    def total_records(self) -> int:
        return len(self._records)

    def get_record(self, sku_id: str) -> ProductImageRecord | None:
        return self._records.get(sku_id.strip())

    def _to_data_uri(self, file_path: Path) -> str | None:
        cached = self._uri_cache.get(file_path)
        if cached is not None:
            return cached
        mime = _MIME_TYPES.get(file_path.suffix.lower())
        if mime is None:
            return None
        try:
            raw = file_path.read_bytes()
        except OSError:
            return None
        if not raw:
            return None
        encoded = base64.b64encode(raw).decode("ascii")
        uri = f"data:{mime};base64,{encoded}"
        self._uri_cache[file_path] = uri
        return uri

    def resolve(self, sku_id: str, category: str) -> ResolvedProductImage:
        """Resolve a SKU to a verified local image or a safe category fallback."""
        clean_sku = sku_id.strip()
        record = self._records.get(clean_sku)

        if (
            record is not None
            and record.verified
            and record.image_status == "verified"
        ):
            safe_path = _is_safe_asset_path(self._base_dir, record.image_path)
            if safe_path is not None:
                uri = self._to_data_uri(safe_path)
                if uri is not None:
                    return ResolvedProductImage(
                        sku_id=clean_sku,
                        image_path=safe_path,
                        relative_path=record.image_path,
                        image_status="verified",
                        image_source=record.image_source,
                        verified=True,
                        is_fallback=False,
                        data_uri=uri,
                    )

        # Product-specific fallback SVG when recorded in manifest (e.g. bespoke product SVG)
        if record is not None and record.image_status in {"fallback", "needs_review"} and record.image_path:
            safe_fb = _is_safe_asset_path(self._base_dir, record.image_path)
            if safe_fb is not None:
                uri = self._to_data_uri(safe_fb)
                if uri is not None:
                    return ResolvedProductImage(
                        sku_id=clean_sku,
                        image_path=safe_fb,
                        relative_path=record.image_path,
                        image_status=record.image_status,
                        image_source=record.image_source,
                        verified=False,
                        is_fallback=True,
                        data_uri=uri,
                    )

        # Category fallback path: category SVG -> default SVG
        fb_rel = fallback_relative_path(category)
        fb_path = _is_safe_asset_path(self._base_dir, fb_rel)
        if fb_path is None:
            fb_rel = "assets/images/fallbacks/default.svg"
            fb_path = _is_safe_asset_path(self._base_dir, fb_rel)

        fb_uri = self._to_data_uri(fb_path) if fb_path is not None else None
        status = record.image_status if record is not None else "missing"
        if status == "verified":
            # Verified record had missing/invalid file on disk -> degrade gracefully
            status = "missing"

        return ResolvedProductImage(
            sku_id=clean_sku,
            image_path=fb_path,
            relative_path=fb_rel if fb_path is not None else "",
            image_status=status,
            image_source=record.image_source if record is not None else "category_fallback",
            verified=False,
            is_fallback=True,
            data_uri=fb_uri,
        )


def load_image_mapper(
    manifest_path: Path | str = Path("data/product_images.csv"),
    base_dir: Path | str | None = None,
) -> ImageMapper:
    """Load SKU image metadata into an ``ImageMapper``.

    Missing or unreadable manifest files do not raise; an empty mapper is
    returned so the UI degrades gracefully to category fallbacks.
    """
    m_path = Path(manifest_path)
    root_dir = Path(base_dir) if base_dir is not None else m_path.resolve().parents[1]

    if not m_path.exists() or not m_path.is_file():
        return ImageMapper(records={}, base_dir=root_dir)

    try:
        df = pd.read_csv(m_path, dtype=str, keep_default_na=False)
    except (pd.errors.EmptyDataError, pd.errors.ParserError, UnicodeDecodeError, OSError):
        return ImageMapper(records={}, base_dir=root_dir)

    if "sku_id" not in df.columns:
        return ImageMapper(records={}, base_dir=root_dir)

    records: dict[str, ProductImageRecord] = {}
    for _, row in df.iterrows():
        sku_id = str(row.get("sku_id", "")).strip()
        if not sku_id:
            continue

        status_raw = str(row.get("image_status", "missing")).strip().lower()
        status = status_raw if status_raw in _VALID_STATUSES else "missing"
        verified = _parse_bool(row.get("verified", False)) and status == "verified"
        confidence = _parse_confidence(row.get("match_confidence", 0.0))

        candidate = ProductImageRecord(
            sku_id=sku_id,
            image_url=str(row.get("image_url", "")).strip(),
            image_path=str(row.get("image_path", "")).strip(),
            image_source=str(row.get("image_source", "")).strip() or "unknown",
            image_status=status,
            match_confidence=confidence,
            verified=verified,
            license=str(row.get("license", "")).strip(),
        )

        # Duplicate SKU handling: prefer verified record, else higher confidence
        existing = records.get(sku_id)
        if existing is None:
            records[sku_id] = candidate
        elif not existing.verified and candidate.verified:
            records[sku_id] = candidate
        elif existing.verified == candidate.verified and candidate.match_confidence > existing.match_confidence:
            records[sku_id] = candidate

    return ImageMapper(records=records, base_dir=root_dir)
