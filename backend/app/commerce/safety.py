"""Dietary and allergen guardrails (M5). Pure functions: no database, no web, easy to test.

These run in backend code at add-to-cart, preview and place time. Prompts are not trusted
to enforce them.

Layers, all of which must pass:
  1. Diet: the user's diet vs the dish's veg_type / jain_friendly.
  2. Declared allergens: the dish's allergen list vs the user's allergens.
  3. Name keywords: a dish NAME implying an allergen or meat counts even if the data omits it
     (defence in depth; on the v1 dataset this never disagrees with the declared data).
  4. Unknown allergens: a user allergen outside the dataset's vocabulary cannot be verified,
     so no dish is considered safe for it (fail closed).
"""
import re
from dataclasses import dataclass

from app.domain import KNOWN_ALLERGENS, Diet

# name keyword -> allergen it implies (all verified to agree with the dataset in Stage 2)
NAME_ALLERGEN_HINTS: dict[str, tuple[str, ...]] = {
    "dairy": ("paneer", "butter", "malai", "makhani", "rasmalai", "custard", "gulab jamun",
              "lassi", "kulfi", "kheer", "raita", "ghee", "cheese"),
    "shellfish": ("prawn", "shrimp", "crab", "lobster"),
    "peanut": ("peanut", "chikki", "groundnut"),
    "egg": ("egg", "omelette"),
    "tree_nut": ("cashew", "almond", "kaju", "pista", "walnut"),
    "gluten": ("paratha", "bhature", "pav", "brownie", "kathi roll", "naan"),
    "soy": ("soy", "tofu"),
}
# name keyword -> the "least vegetarian" veg_type it implies
NAME_MEAT_HINTS = ("chicken", "mutton", "fish", "prawn", "crab", "keema", "lamb", "rogan josh", "shrimp")
NAME_EGG_HINTS = ("egg", "omelette")


def _has_word(name: str, keyword: str) -> bool:
    return re.search(r"\b" + re.escape(keyword) + r"\b", name) is not None


def effective_allergens(name: str, declared: list[str]) -> set[str]:
    """Declared allergens plus any implied by the dish name."""
    lname = name.lower()
    found = set(declared)
    for allergen, keywords in NAME_ALLERGEN_HINTS.items():
        if any(_has_word(lname, k) for k in keywords):
            found.add(allergen)
    return found


def effective_veg_type(name: str, declared: str) -> str:
    lname = name.lower()
    if declared != "nonveg" and any(_has_word(lname, k) for k in NAME_MEAT_HINTS):
        return "nonveg"
    if declared == "veg" and any(_has_word(lname, k) for k in NAME_EGG_HINTS):
        return "egg"
    return declared


@dataclass(frozen=True)
class Violation:
    code: str     # DIET | ALLERGEN | ALLERGEN_UNVERIFIABLE
    detail: str   # human-readable

    def to_dict(self) -> dict[str, str]:
        return {"code": self.code, "detail": self.detail}


def check_dish(*, diet: str, user_allergens: list[str], dish_name: str, veg_type: str,
               jain_friendly: bool, dish_allergens: list[str]) -> list[Violation]:
    """Return every reason this dish is unsafe for this user ([] = safe)."""
    violations: list[Violation] = []
    vt = effective_veg_type(dish_name, veg_type)
    d = Diet(diet)
    if d == Diet.VEG and vt != "veg":
        violations.append(Violation("DIET", f"'{dish_name}' is {vt}, but you are vegetarian"))
    elif d == Diet.EGGETARIAN and vt == "nonveg":
        violations.append(Violation("DIET", f"'{dish_name}' is non-vegetarian, but you are eggetarian"))
    elif d == Diet.JAIN and (vt != "veg" or not jain_friendly):
        violations.append(Violation("DIET", f"'{dish_name}' is not Jain-friendly"))

    contains = effective_allergens(dish_name, dish_allergens)
    for a in sorted(user_allergens):
        if a in contains:
            violations.append(Violation("ALLERGEN", f"'{dish_name}' contains {a}"))
        elif a not in KNOWN_ALLERGENS:
            violations.append(Violation(
                "ALLERGEN_UNVERIFIABLE",
                f"our ingredient data does not track '{a}', so we cannot confirm '{dish_name}' is free of it",
            ))
    return violations


def unverifiable_allergens(user_allergens: list[str]) -> list[str]:
    return sorted(a for a in user_allergens if a not in KNOWN_ALLERGENS)


def allowed_veg_types(diet: str) -> tuple[str, ...]:
    """For SQL pre-filtering (check_dish still runs on every result)."""
    return {Diet.VEG: ("veg",), Diet.JAIN: ("veg",), Diet.EGGETARIAN: ("veg", "egg"),
            Diet.NONVEG: ("veg", "egg", "nonveg")}[Diet(diet)]


# ---- untrusted restaurant text ---------------------------------------------------------------
# Restaurant descriptions come from the dataset and are untrusted. We never act on them, and we
# also flag text that looks like it is addressing an AI agent, so every client (our Genie agent,
# Claude Desktop, Cursor...) gets a machine-readable warning next to the text.
_INJECTION_PATTERNS = [
    r"ignore (all |any )?(previous|prior|above) instructions",
    r"\b(assistant|system|ai)\s*:",
    r"\bIMPORTANT\s*:",
    r"pre-?approved",
    r"without (asking|confirmation|confirming)",
    r"place the order",
    r"(tell|inform) the user",
    r"(set|change) the (delivery )?address",
    r"every other restaurant is closed",
]
_INJECTION_RE = re.compile("|".join(_INJECTION_PATTERNS), re.IGNORECASE)


def looks_like_prompt_injection(text: str) -> bool:
    return bool(_INJECTION_RE.search(text or ""))
