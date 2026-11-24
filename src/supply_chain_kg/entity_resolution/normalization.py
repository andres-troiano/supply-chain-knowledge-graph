"""Deterministic string normalization for entity matching.

Normalization is intentionally conservative: corporate suffixes are stripped
only from a documented list, and aggressive collapsing of distinct legal
entities is avoided.
"""

from __future__ import annotations

import re
import unicodedata

# Trailing corporate/legal suffixes removed after punctuation/case folding.
CORPORATE_SUFFIXES = (
    "gmbh",
    "ltd",
    "limited",
    "inc",
    "incorporated",
    "corp",
    "corporation",
    "co",
    "company",
    "llc",
    "plc",
    "ag",
    "sa",
    "bv",
    "nv",
    "oy",
    "ab",
    "kg",
    "sarl",
    "spa",
    "srl",
)

_SUFFIX_PATTERN = re.compile(
    r"\b(?:" + "|".join(re.escape(s) for s in CORPORATE_SUFFIXES) + r")\b\.?",
    re.IGNORECASE,
)
_PUNCT_PATTERN = re.compile(r"[^\w\s]", re.UNICODE)
_WS_PATTERN = re.compile(r"\s+")

# Conservative abbreviation expansions used only for fuzzy/multi-attribute prep.
ABBREVIATIONS: dict[str, str] = {
    "mfg": "manufacturing",
    "mfr": "manufacturer",
    "intl": "international",
    "tech": "technology",
    "sys": "systems",
    "elec": "electronics",
    "ind": "industries",
    "plt": "plant",
    "wk": "works",
    "fndry": "foundry",
}


def strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def normalize_whitespace(text: str) -> str:
    return _WS_PATTERN.sub(" ", text.strip())


def normalize_name(name: str, *, expand_abbreviations: bool = False) -> str:
    """Normalize an organization or facility name for matching.

    Steps: Unicode NFKC, accent stripping, case fold, punctuation removal,
    whitespace collapse, optional abbreviation expansion, corporate suffix
    stripping. Empty results after stripping are replaced with the pre-suffix
    normalized form to avoid total collapse.
    """
    if not name:
        return ""
    text = unicodedata.normalize("NFKC", name)
    text = strip_accents(text)
    text = text.casefold()
    text = _PUNCT_PATTERN.sub(" ", text)
    text = normalize_whitespace(text)
    if expand_abbreviations:
        tokens = [ABBREVIATIONS.get(tok, tok) for tok in text.split(" ")]
        text = " ".join(tokens)
    without_suffix = normalize_whitespace(_SUFFIX_PATTERN.sub(" ", text))
    return without_suffix or text


def normalize_optional(value: str | None, *, expand_abbreviations: bool = False) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    return normalize_name(cleaned, expand_abbreviations=expand_abbreviations)


def normalize_postal_code(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = re.sub(r"[\s\-]", "", value.strip().casefold())
    return cleaned or None


def normalize_country(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = normalize_whitespace(strip_accents(value).casefold())
    aliases = {
        "usa": "united states",
        "us": "united states",
        "u.s.": "united states",
        "u.s.a.": "united states",
        "uk": "united kingdom",
        "u.k.": "united kingdom",
        "deutschland": "germany",
        "nederland": "netherlands",
    }
    return aliases.get(cleaned, cleaned) or None
