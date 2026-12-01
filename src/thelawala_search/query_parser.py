"""Query understanding, normalization, and intent extraction."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable

from thelawala_search.data_loader import normalize_text, parse_size

_MAX_PRICE_RE = re.compile(
    r"\b(?:under|below|less\s+than|max|within|upto|up\s+to)\s*(?:rs\.?|inr|₹)?\s*(\d+(?:\.\d+)?)\b"
    r"|(?:<=|₹)\s*(\d+(?:\.\d+)?)\b"
)
_MIN_PRICE_RE = re.compile(
    r"\b(?:above|over|more\s+than|min|at\s+least|from)\s*(?:rs\.?|inr|₹)?\s*(\d+(?:\.\d+)?)\b"
    r"|(?:>=)\s*(\d+(?:\.\d+)?)\b"
)
_SIZE_RE = re.compile(
    r"\b(\d+(?:\.\d+)?\s*(?:kg|kgs|g|gm|gms|grams?|ml|l|ltr|litres?|liters?|pcs?|pieces?))\b"
)
_CHEAP_RE = re.compile(
    r"\b(?:cheapest|cheap|lowest\s+price|low\s+price|budget|affordable)\b"
)
_TOKEN_RE = re.compile(r"[^\s.,!?;:\"'()\[\]{}/\\|<>@#$%^&*~`+=_-]+")

_STOP_WORDS: frozenset[str] = frozenset(
    {"a", "an", "the", "for", "of", "in", "on", "with", "and", "or", "rs", "inr"}
)

_FLAVORED_MILK_TERMS: frozenset[str] = frozenset(
    {
        "chocolate",
        "chocolaate",
        "choclate",
        "choco",
        "flavoured",
        "flavored",
        "flavour",
        "flavor",
        "powder",
        "badam",
        "kesar",
        "strawberry",
        "mango",
        "shake",
        "sweet",
    }
)

# Multi-word phrases are applied before single-token aliases.
_PHRASE_ALIASES: tuple[tuple[str, str], ...] = (
    ("kandi pappu", "toor dal"),
    ("red lentils", "masoor dal"),
    ("red lentil", "masoor dal"),
    ("pigeon pea", "toor dal"),
    ("pigeon peas", "toor dal"),
)

_TOKEN_ALIASES: dict[str, str] = {
    # Telugu / transliterated
    "paalu": "milk",
    "palu": "milk",
    "పాలు": "milk",
    "perugu": "curd",
    "పెరుగు": "curd",
    "kandipappu": "toor dal",
    "కందిపప్పు": "toor dal",
    "biyyam": "rice",
    "బియ్యం": "rice",
    "vankaya": "brinjal",
    "vankai": "brinjal",
    "వంకాయ": "brinjal",
    "munagakaya": "drumstick",
    "munakkaya": "drumstick",
    "మునగకాయ": "drumstick",
    "sorakaya": "bottle gourd",
    "anapakaya": "bottle gourd",
    "ullipaya": "onion",
    "bangaladumpa": "potato",
    "neyyi": "ghee",
    "venna": "butter",
    "nune": "oil",
    "pindi": "atta",
    # Hindi / transliterated
    "दूध": "milk",
    "doodh": "milk",
    "dudh": "milk",
    "चावल": "rice",
    "chawal": "rice",
    "दही": "curd",
    "dahi": "curd",
    "आटा": "atta",
    "aata": "atta",
    "घी": "ghee",
    "तेल": "oil",
    "tel": "oil",
    "चीनी": "sugar",
    "cheeni": "sugar",
    "नमक": "salt",
    "namak": "salt",
    "प्याज": "onion",
    "pyaz": "onion",
    "pyaaz": "onion",
    "आलू": "potato",
    "aloo": "potato",
    "aalu": "potato",
    "टमाटर": "tomato",
    "tamatar": "tomato",
    "हल्दी": "turmeric",
    "haldi": "turmeric",
    "दाल": "dal",
    "daal": "dal",
    "arhar": "toor",
    # English synonyms
    "eggplant": "brinjal",
    "aubergine": "brinjal",
    "yogurt": "curd",
    "yoghurt": "curd",
}


@dataclass(frozen=True)
class ParsedQuery:
    """Structured representation of a customer search query."""

    raw_query: str
    normalized_query: str
    expanded_query: str
    tokens: tuple[str, ...]
    brand: str | None = None
    min_price: float | None = None
    max_price: float | None = None
    sort_by_price: bool = False
    target_size_value: float | None = None
    target_size_unit: str | None = None
    is_milk_query: bool = False
    wants_flavored_milk: bool = False


def _extract_price(
    pattern: re.Pattern[str], text: str
) -> tuple[float | None, str]:
    """Extract the first matching price constraint and strip it from text."""
    match = pattern.search(text)
    if not match:
        return None, text
    raw_num = next((g for g in match.groups() if g is not None), None)
    value = float(raw_num) if raw_num is not None else None
    cleaned = f"{text[:match.start()]} {text[match.end():]}"
    return value, normalize_text(cleaned)


def _extract_size(text: str) -> tuple[float | None, str | None, str]:
    """Extract canonical pack size from text and strip the matched phrase."""
    match = _SIZE_RE.search(text)
    if not match:
        return None, None, text
    val, unit = parse_size(match.group(1))
    if val is None or unit is None:
        return None, None, text
    cleaned = f"{text[:match.start()]} {text[match.end():]}"
    return val, unit, normalize_text(cleaned)


def _apply_aliases(text: str) -> str:
    """Expand multi-word and single-token local-language aliases/synonyms."""
    if not text:
        return ""
    updated = text
    for phrase, replacement in _PHRASE_ALIASES:
        pattern = re.compile(rf"(?<!\w){re.escape(phrase)}(?!\w)", re.UNICODE)
        updated = pattern.sub(replacement, updated)

    expanded_tokens: list[str] = []
    for tok in _TOKEN_RE.findall(updated):
        mapped = _TOKEN_ALIASES.get(tok, tok)
        expanded_tokens.extend(mapped.split())
    return " ".join(expanded_tokens)


def _match_brand(text: str, known_brands: Iterable[str]) -> str | None:
    """Match the longest whole-word brand name present in text."""
    if not text:
        return None
    normalized_brands = sorted(
        {normalize_text(b) for b in known_brands if normalize_text(b)},
        key=len,
        reverse=True,
    )
    for brand in normalized_brands:
        pattern = re.compile(rf"(?<!\w){re.escape(brand)}(?!\w)", re.UNICODE)
        if pattern.search(text):
            return brand
    return None


def parse_query(
    query: str | None,
    known_brands: Iterable[str] = (),
) -> ParsedQuery:
    """Parse a raw customer search string into structured search intent."""
    raw = "" if query is None else str(query)
    norm = normalize_text(raw)
    if not norm:
        return ParsedQuery(
            raw_query=raw,
            normalized_query="",
            expanded_query="",
            tokens=(),
        )

    max_price, working = _extract_price(_MAX_PRICE_RE, norm)
    min_price, working = _extract_price(_MIN_PRICE_RE, working)
    size_val, size_unit, working = _extract_size(working)

    sort_by_price = bool(_CHEAP_RE.search(working))
    if sort_by_price:
        working = normalize_text(_CHEAP_RE.sub(" ", working))

    expanded = _apply_aliases(working)
    brand = _match_brand(expanded, known_brands)

    tokens = tuple(
        tok
        for tok in _TOKEN_RE.findall(expanded)
        if tok and tok not in _STOP_WORDS
    )

    token_set = set(tokens)
    is_milk_query = "milk" in token_set
    wants_flavored_milk = bool(token_set & _FLAVORED_MILK_TERMS)

    return ParsedQuery(
        raw_query=raw,
        normalized_query=norm,
        expanded_query=expanded,
        tokens=tokens,
        brand=brand,
        min_price=min_price,
        max_price=max_price,
        sort_by_price=sort_by_price,
        target_size_value=size_val,
        target_size_unit=size_unit,
        is_milk_query=is_milk_query,
        wants_flavored_milk=wants_flavored_milk,
    )
