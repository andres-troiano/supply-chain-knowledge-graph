"""Human-readable item aliases for the M5.0 world.

Generated catalog items carry code-like names (``Item-0042-component``). Real
documents never refer to products that way, so each item receives a small set
of product-style surface forms:

1. a unique full name (``"stainless hydraulic seal"``),
2. a unique variant (``"hydraulic seal, stainless type"``),
3. a generic head noun shared by every item built from the same noun
   (``"hydraulic seal"``) - deliberately ambiguous.

Names are keyed deterministically by the item's position within its category,
so they are stable for a given dataset regardless of the RNG. The RNG only
decides which optional extra variants are attached.
"""

from __future__ import annotations

from random import Random

from supply_chain_kg.models import Dataset, ItemCategory

_NOUNS: dict[ItemCategory, list[str]] = {
    ItemCategory.RAW_MATERIAL: [
        "aluminium billet", "copper rod", "steel coil", "nylon resin", "rubber compound",
        "titanium bar", "zinc ingot", "glass fibre mat", "silicone sheet", "brass stock",
        "carbon fibre roll", "polymer pellet", "tungsten wire", "magnesium plate",
    ],
    ItemCategory.COMPONENT: [
        "hydraulic seal", "ball bearing", "flange gasket", "pressure valve", "relay switch",
        "drive shaft", "cooling fan", "solenoid coil", "fuel injector", "spring clip",
        "thermal sensor", "cable harness", "pump impeller", "gear wheel",
    ],
    ItemCategory.SUBASSEMBLY: [
        "gearbox unit", "control board", "pump cartridge", "actuator module", "brake caliper",
        "heat exchanger", "motor stator", "valve manifold", "sensor array", "clutch pack",
        "power inverter", "coupling assembly", "filter housing", "steering rack",
    ],
    ItemCategory.FINISHED_PRODUCT: [
        "centrifugal pump", "gate valve", "motor controller", "compressor unit", "hydraulic press",
        "inverter drive", "cooling module", "transmission kit", "sensor pack", "power tool kit",
        "turbine blade set", "diagnostic scanner", "hoist assembly", "battery charger",
    ],
}

_MODIFIERS: list[str] = [
    "stainless", "compact", "heavy-duty", "low-noise", "precision", "high-torque",
    "corrosion-resistant", "lightweight", "industrial", "sealed", "modular", "reinforced",
    "dual-stage", "marine-grade", "high-temperature", "micro", "extended-life", "flanged",
]

_ORDINALS = ["II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"]


def _alias_for(category: ItemCategory, k: int) -> tuple[str, str, str]:
    """Return ``(full_name, variant, head_noun)`` for the k-th item of a category."""
    nouns = _NOUNS[category]
    noun = nouns[k % len(nouns)]
    cycle = k // len(nouns)
    modifier = _MODIFIERS[cycle % len(_MODIFIERS)]
    overflow = cycle // len(_MODIFIERS)
    full = f"{modifier} {noun}"
    variant = f"{noun}, {modifier} type"
    if overflow:  # keep uniqueness for very large catalogs
        suffix = _ORDINALS[(overflow - 1) % len(_ORDINALS)]
        full = f"{full} {suffix}"
        variant = f"{variant} {suffix}"
    return full, variant, noun


def build_item_aliases(dataset: Dataset, rng: Random) -> dict[str, list[str]]:
    """Human-readable aliases for code-like ``Item-NNNN-category`` names.

    Returns ``{item_id: [unique_full_name, (unique_variant), head_noun]}``. The
    head noun is shared by several items and is the only intentionally
    ambiguous surface form. Order is deterministic for a given dataset and seed.
    """
    counters: dict[ItemCategory, int] = {c: 0 for c in ItemCategory}
    aliases: dict[str, list[str]] = {}
    for item in sorted(dataset.items, key=lambda i: i.id):
        k = counters[item.category]
        counters[item.category] += 1
        full, variant, head = _alias_for(item.category, k)
        entries = [full]
        if rng.random() < 0.7:
            entries.append(variant)
        entries.append(head)
        aliases[item.id] = entries
    return aliases


def split_alias_forms(
    item_aliases: dict[str, list[str]],
) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """Split aliases into (unique per item, ambiguous surface -> sorted item ids).

    A surface form (case-insensitive) mapping to exactly one item is unique; a
    surface form shared by two or more items is ambiguous.
    """
    owners: dict[str, set[str]] = {}
    for item_id, forms in item_aliases.items():
        for form in forms:
            owners.setdefault(form.lower(), set()).add(item_id)
    unique: dict[str, list[str]] = {}
    for item_id, forms in item_aliases.items():
        unique[item_id] = [f for f in forms if len(owners[f.lower()]) == 1]
    ambiguous: dict[str, list[str]] = {}
    for item_id, forms in item_aliases.items():
        for form in forms:
            ids = owners[form.lower()]
            if len(ids) > 1:
                ambiguous.setdefault(form, sorted(ids))
    return unique, ambiguous
