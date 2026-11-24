"""Documented source corruption mechanisms for heterogeneous record generation.

Frequencies are approximate targets applied per record; combinations are allowed.
Corruption never encodes the canonical id in source identifiers or matchable
hidden fields.
"""

from __future__ import annotations

import random
import unicodedata
from dataclasses import dataclass

# Approximate application probabilities when a record is corrupted
CORRUPTION_FREQUENCIES: dict[str, float] = {
    "case_difference": 0.25,
    "punctuation_whitespace": 0.20,
    "accent_transliteration": 0.10,
    "corporate_suffix": 0.30,
    "abbreviation": 0.15,
    "token_reordering": 0.10,
    "typographical_error": 0.20,
    "alternative_naming": 0.15,
    "missing_attribute": 0.25,
    "conflicting_attribute": 0.10,
}


SUFFIXES = [" GmbH", " Ltd.", " Inc.", " AG", " AB", " LLC", " Corp."]
ABBREV_MAP = {
    "Manufacturing": "Mfg",
    "Electronics": "Elec",
    "International": "Intl",
    "Systems": "Sys",
    "Plant": "Plt",
    "Works": "Wk",
    "Foundry": "Fndry",
    "Manchester": "Mcr",
    "Components": "Comp",
}


@dataclass
class CorruptionResult:
    name: str
    country: str | None
    city: str | None
    address: str | None
    postal_code: str | None
    labels: list[str]


def _toggle_case(text: str, rng: random.Random) -> str:
    choice = rng.choice(["upper", "lower", "title"])
    if choice == "upper":
        return text.upper()
    if choice == "lower":
        return text.lower()
    return text.title()


def _punctuate(text: str, rng: random.Random) -> str:
    text = text.replace(" ", rng.choice([" ", "  ", " - ", ", "]))
    if rng.random() < 0.5:
        text = text.replace("-", "—")
    return " ".join(text.split()) if rng.random() < 0.3 else text


def _add_accent(text: str, rng: random.Random) -> str:
    replacements = {"o": "ö", "a": "á", "e": "é", "u": "ü", "n": "ñ"}
    chars = list(text)
    indices = [i for i, c in enumerate(chars) if c.lower() in replacements]
    if not indices:
        return text
    i = rng.choice(indices)
    ch = chars[i]
    rep = replacements[ch.lower()]
    chars[i] = rep.upper() if ch.isupper() else rep
    return "".join(chars)


def _suffix_variant(text: str, rng: random.Random) -> str:
    for suffix in SUFFIXES:
        if text.endswith(suffix.strip()) or text.endswith(suffix):
            # strip or replace
            base = text
            for s in SUFFIXES:
                if base.endswith(s):
                    base = base[: -len(s)].rstrip(" .,")
                    break
            if rng.random() < 0.5:
                return base
            return base + rng.choice(SUFFIXES)
    return text + rng.choice(SUFFIXES)


def _abbreviate(text: str, rng: random.Random) -> str:
    keys = [k for k in ABBREV_MAP if k in text]
    if not keys:
        return text
    key = rng.choice(keys)
    return text.replace(key, ABBREV_MAP[key], 1)


def _reorder_tokens(text: str, rng: random.Random) -> str:
    tokens = text.replace(",", " ").split()
    if len(tokens) < 2:
        return text
    i = rng.randrange(len(tokens) - 1)
    tokens[i], tokens[i + 1] = tokens[i + 1], tokens[i]
    return " ".join(tokens)


def _typo(text: str, rng: random.Random) -> str:
    if len(text) < 4:
        return text
    chars = list(text)
    i = rng.randrange(1, len(chars) - 1)
    op = rng.choice(["swap", "drop", "duplicate", "replace"])
    if op == "swap" and i + 1 < len(chars):
        chars[i], chars[i + 1] = chars[i + 1], chars[i]
    elif op == "drop":
        del chars[i]
    elif op == "duplicate":
        chars.insert(i, chars[i])
    else:
        chars[i] = rng.choice("abcdefghijklmnopqrstuvwxyz")
    return "".join(chars)


def _alt_name(text: str, rng: random.Random) -> str:
    prefixes = ["", "The ", ""]
    extras = [" Co", " Group", " Industries", ""]
    return rng.choice(prefixes) + text + rng.choice(extras)


def corrupt_record(
    *,
    name: str,
    country: str | None,
    city: str | None,
    address: str | None,
    postal_code: str | None,
    rng: random.Random,
    force_labels: list[str] | None = None,
) -> CorruptionResult:
    labels: list[str] = []
    out_name = name
    out_country = country
    out_city = city
    out_address = address
    out_postal = postal_code

    planned = list(force_labels or [])
    if not planned:
        for label, prob in CORRUPTION_FREQUENCIES.items():
            if label in {"missing_attribute", "conflicting_attribute"}:
                continue
            if rng.random() < prob:
                planned.append(label)
        if rng.random() < CORRUPTION_FREQUENCIES["missing_attribute"]:
            planned.append("missing_attribute")
        if rng.random() < CORRUPTION_FREQUENCIES["conflicting_attribute"]:
            planned.append("conflicting_attribute")

    for label in planned:
        if label == "case_difference":
            out_name = _toggle_case(out_name, rng)
            labels.append(label)
        elif label == "punctuation_whitespace":
            out_name = _punctuate(out_name, rng)
            labels.append(label)
        elif label == "accent_transliteration":
            out_name = _add_accent(out_name, rng)
            if out_city:
                out_city = _add_accent(out_city, rng)
            labels.append(label)
        elif label == "corporate_suffix":
            out_name = _suffix_variant(out_name, rng)
            labels.append(label)
        elif label == "abbreviation":
            out_name = _abbreviate(out_name, rng)
            labels.append(label)
        elif label == "token_reordering":
            out_name = _reorder_tokens(out_name, rng)
            labels.append(label)
        elif label == "typographical_error":
            out_name = _typo(out_name, rng)
            labels.append(label)
        elif label == "alternative_naming":
            out_name = _alt_name(out_name, rng)
            labels.append(label)
        elif label == "missing_attribute":
            attr = rng.choice(["country", "city", "address", "postal_code"])
            if attr == "country":
                out_country = None
            elif attr == "city":
                out_city = None
            elif attr == "address":
                out_address = None
            else:
                out_postal = None
            labels.append(label)
        elif label == "conflicting_attribute":
            # Wrong but plausible city/country — matching context only
            out_country = rng.choice(["France", "Italy", "Spain", "Poland"])
            labels.append(label)

    # Ensure unicode normalization form doesn't hide accents incorrectly
    out_name = unicodedata.normalize("NFC", out_name)
    return CorruptionResult(
        name=out_name,
        country=out_country,
        city=out_city,
        address=out_address,
        postal_code=out_postal,
        labels=sorted(set(labels)),
    )
