"""Query understanding, normalization, and intent extraction."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable

from .data_loader import normalize_text, parse_size

_MAX_PRICE_RE = re.compile(
    r"\b(?:under|below|less\s+than|max|within|upto|up\s+to)\s*(?:rs\.?|inr|₹)?\s*(\d+(?:\.\d+)?)\b"
    r"|(?:<=|₹)\s*(\d+(?:\.\d+)?)\b"
)
_MIN_PRICE_RE = re.compile(
    r"\b(?:above|over|more\s+than|min|at\s+least|from)\s*(?:rs\.?|inr|₹)?\s*(\d+(?:\.\d+)?)\b"
    r"|(?:>=)\s*(\d+(?:\.\d+)?)\b"
)
_SIZE_RE = re.compile(
    r"\b(\d+(?:\.\d+)?\s*(?:kg|kgs|g|gm|gms|grams?|ml|l|ltr|ltrs|litres?|liters?|pcs?|pieces?|nos))\b"
)
_BARE_TRAILING_NUM_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*$")
_CHEAP_RE = re.compile(
    r"\b(?:cheapest|cheap|lowest\s+price|lowest|low\s+price|budget|affordable)\b"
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

# Multi-word phrases applied before single-token aliases.
_PHRASE_ALIASES: tuple[tuple[str, str], ...] = (
    ("kandi pappu", "toor dal"),
    ("కంది పప్పు", "toor dal"),
    ("pesara pappu", "moong dal"),
    ("senaga pappu", "chana dal"),
    ("biyyam pindi", "rice flour"),
    ("kobbari kaya", "coconut"),
    ("gede paalu", "buffalo milk"),
    ("low fat milk", "double toned milk"),
    ("red lentils", "masoor dal"),
    ("red lentil", "masoor dal"),
    ("pigeon pea", "toor dal"),
    ("pigeon peas", "toor dal"),
    ("refined oil", "sunflower oil"),
    ("idly rava", "bombay rava"),
    ("idli rava", "bombay rava"),
    ("dish wash", "dishwash"),
    ("lady finger", "lady finger"),
)

_TOKEN_ALIASES: dict[str, str] = {
    # Telugu / transliterated
    "paalu": "milk",
    "paal": "milk",
    "palu": "milk",
    "పాలు": "milk",
    "perugu": "curd",
    "పెరుగు": "curd",
    "majjiga": "buttermilk",
    "మజ్జిగ": "buttermilk",
    "kandipappu": "toor dal",
    "కందిపప్పు": "toor dal",
    "pesarapappu": "moong dal",
    "pappu": "dal",
    "biyyam": "rice",
    "బియ్యం": "rice",
    "vankaya": "brinjal",
    "vankai": "brinjal",
    "వంకాయ": "brinjal",
    "munagakaya": "drumstick",
    "munakkaya": "drumstick",
    "మునగకాయ": "drumstick",
    "bendakaya": "lady finger",
    "sorakaya": "bottle gourd",
    "anapakaya": "bottle gourd",
    "ullipaya": "onion",
    "ఉల్లిపాయ": "onion",
    "tamata": "tomato",
    "టమాట": "tomato",
    "bangaladumpa": "potato",
    "allam": "ginger",
    "vellulli": "garlic",
    "kothimeera": "coriander",
    "palakura": "spinach",
    "nimmakaya": "lemon",
    "నిమ్మకాయ": "lemon",
    "pasupu": "turmeric powder",
    "పసుపు": "turmeric powder",
    "chintapandu": "tamarind",
    "చింతపండు": "tamarind",
    "bellam": "jaggery",
    "బెల్లం": "jaggery",
    "gudlu": "eggs",
    "గుడ్లు": "eggs",
    "kobbarikaya": "coconut",
    "neyyi": "ghee",
    "నెయ్యి": "ghee",
    "venna": "butter",
    "nune": "oil",
    "pindi": "atta",
    "sabbu": "soap",
    # Hindi / transliterated
    "दूध": "milk",
    "doodh": "milk",
    "dudh": "milk",
    "चावल": "rice",
    "chawal": "rice",
    "दही": "curd",
    "dahi": "curd",
    "chaas": "buttermilk",
    "आटा": "atta",
    "aata": "atta",
    "ata": "atta",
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
    "alu": "potato",
    "टमाटर": "tomato",
    "tamatar": "tomato",
    "हल्दी": "turmeric",
    "haldi": "turmeric",
    "दाल": "dal",
    "daal": "dal",
    "arhar": "toor",
    "baingan": "brinjal",
    "bhindi": "lady finger",
    "adrak": "ginger",
    "lehsun": "garlic",
    "palak": "spinach",
    "nimbu": "lemon",
    "imli": "tamarind",
    "jeera": "cumin",
    # Common query shortcuts & typos
    "chai": "tea",
    "eggplant": "brinjal",
    "aubergine": "brinjal",
    "yogurt": "curd",
    "yoghurt": "curd",
    "moringa": "drumstick",
    "maggi": "instant noodles",
    "maggie": "instant noodles",
    "phenyl": "floor cleaner",
    "harpic": "toilet cleaner",
    "pampers": "baby diapers",
    "panner": "paneer",
    "paner": "paneer",
    "panneer": "paneer",
    "choclate": "chocolate",
    "chocolaate": "chocolate",
    "bscuits": "biscuits",
    "drumsticck": "drumstick",
    "turmaric": "turmeric",
}

_BRAND_ALIASES: dict[str, str] = {
    "godavari": "godavari dairy",
    "amma kitchen": "ammas kitchen",
    "golconda": "golconda grains",
    "annapurna": "annapurna mills",
    "banjara": "banjara spice",
    "malabar": "malabar leaf",
    "krishna": "krishna valley",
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
    if match:
        val, unit = parse_size(match.group(1))
        if val is not None and unit is not None:
            cleaned = f"{text[:match.start()]} {text[match.end():]}"
            return val, unit, normalize_text(cleaned)

    # Shorthand like "atta 5" or "eggs 6"
    bare = _BARE_TRAILING_NUM_RE.search(text)
    if bare:
        amount = float(bare.group(1))
        prefix = text[: bare.start()].strip()
        if amount > 0:
            if re.search(r"\b(atta|rice|dal|flour|sugar|poha|rava)\b", prefix):
                return amount * 1000.0, "g", normalize_text(prefix)
            if re.search(r"\b(eggs?)\b", prefix):
                return amount, "pcs", normalize_text(prefix)

    return None, None, text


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
        mapped = _TOKEN_ALIASES.get(tok)
        if mapped is None and tok.isascii():
            collapsed_2 = re.sub(r"(.)\1{2,}", r"\1\1", tok)
            collapsed_1 = re.sub(r"(.)\1+", r"\1", tok)
            mapped = _TOKEN_ALIASES.get(collapsed_2) or _TOKEN_ALIASES.get(collapsed_1)
        expanded_tokens.extend((mapped or tok).split())
    return " ".join(expanded_tokens)


def _match_brand(text: str, known_brands: Iterable[str]) -> str | None:
    """Match the longest whole-word brand name or alias present in text."""
    if not text:
        return None
    normalized_set = {normalize_text(b) for b in known_brands if normalize_text(b)}
    for brand in sorted(normalized_set, key=len, reverse=True):
        pattern = re.compile(rf"(?<!\w){re.escape(brand)}(?!\w)", re.UNICODE)
        if pattern.search(text):
            return brand
    for alias, canonical in sorted(_BRAND_ALIASES.items(), key=lambda x: len(x[0]), reverse=True):
        if canonical in normalized_set:
            pattern = re.compile(rf"(?<!\w){re.escape(alias)}(?!\w)", re.UNICODE)
            if pattern.search(text):
                return canonical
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
