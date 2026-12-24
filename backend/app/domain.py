"""Domain vocabulary shared by every layer: diets, allergens, cities.

Kept free of database/web code so the safety rules can import it and be unit-tested alone.
"""
from enum import Enum


class Diet(str, Enum):
    VEG = "veg"                # vegetarian: no meat, no egg
    EGGETARIAN = "eggetarian"  # vegetarian + egg
    JAIN = "jain"              # vegetarian + jain_friendly dishes only
    NONVEG = "nonveg"          # everything


_DIET_ALIASES = {
    "veg": Diet.VEG, "vegetarian": Diet.VEG, "pure veg": Diet.VEG,
    "eggetarian": Diet.EGGETARIAN, "egg": Diet.EGGETARIAN, "ovo-vegetarian": Diet.EGGETARIAN,
    "jain": Diet.JAIN,
    "nonveg": Diet.NONVEG, "non-veg": Diet.NONVEG, "non veg": Diet.NONVEG,
    "non-vegetarian": Diet.NONVEG, "non_vegetarian": Diet.NONVEG, "nonvegetarian": Diet.NONVEG,
}


def normalize_diet(value: str | Diet) -> Diet:
    if isinstance(value, Diet):
        return value
    key = " ".join(value.strip().lower().replace("_", "-").split())
    if key in _DIET_ALIASES:
        return _DIET_ALIASES[key]
    raise ValueError(f"unknown diet '{value}'; use one of: veg, eggetarian, jain, nonveg")


# The exact allergen vocabulary used by the dataset (verified in Stage 0, docs/DATASET.md).
KNOWN_ALLERGENS = frozenset({"dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"})

_ALLERGEN_ALIASES = {
    "peanuts": "peanut", "groundnut": "peanut", "groundnuts": "peanut",
    "tree nut": "tree_nut", "tree nuts": "tree_nut", "tree_nuts": "tree_nut", "treenut": "tree_nut",
    "nuts": "tree_nut", "cashew": "tree_nut", "almond": "tree_nut",
    "milk": "dairy", "lactose": "dairy",
    "wheat": "gluten",
    "eggs": "egg",
    "soya": "soy", "soybean": "soy",
    "prawn": "shellfish", "prawns": "shellfish", "shrimp": "shellfish", "crab": "shellfish",
}


def normalize_allergen(value: str) -> str:
    """Lower-case and map common synonyms onto the dataset vocabulary.

    Unknown allergens (e.g. "sesame") are KEPT as-is on purpose: the safety layer treats an
    allergen it cannot verify as a reason to refuse, rather than silently dropping it.
    """
    v = " ".join(value.strip().lower().split())
    v = _ALLERGEN_ALIASES.get(v, v)
    return v.replace(" ", "_")


def normalize_allergens(values: list[str] | None) -> list[str]:
    out: list[str] = []
    for raw in values or []:
        if not raw or not raw.strip():
            continue
        a = normalize_allergen(raw)
        if a not in out:
            out.append(a)
    # "nuts" is ambiguous: protect against both kinds of nut
    if any(r.strip().lower() == "nuts" for r in values or []) and "peanut" not in out:
        out.append("peanut")
    return sorted(out)


# City centres used as the default delivery point when an address has no coordinates.
CITY_CENTERS: dict[str, tuple[float, float]] = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707),
    "Pune": (18.5204, 73.8567),
}
_CITY_ALIASES = {"bangalore": "Bengaluru", "bombay": "Mumbai", "new delhi": "Delhi", "madras": "Chennai"}


def normalize_city(value: str) -> str:
    v = value.strip()
    for c in CITY_CENTERS:
        if c.lower() == v.lower():
            return c
    if v.lower() in _CITY_ALIASES:
        return _CITY_ALIASES[v.lower()]
    raise ValueError(f"we deliver only in: {', '.join(CITY_CENTERS)}")
