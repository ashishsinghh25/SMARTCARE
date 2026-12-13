"""Prescription safeguards for the pharmacy module.

The rule is "prescription needed unless known otherwise":

1. Controlled substances (narcotic, psychotropic and similar) cannot be listed or ordered at all.
2. An item may be sold without a prescription only if EVERY ingredient is on the short list below and
   it is not an injection or infusion. Everything else needs a prescription, whatever the pharmacy
   ticks. The result is worked out again each time, so changing a stored flag cannot bypass it.
3. A pharmacy may always be stricter and ask for a prescription for a listed item too.

These lists are a small, cautious set for a college prototype. They are NOT the legal drug schedules;
a registered pharmacist has to replace them before any real use.
"""
from __future__ import annotations

import re
from datetime import timedelta
from typing import Any, Iterable

from app.services.partner_service import india_now, parse_iso

# A prescription older than this is not accepted (prototype rule, checked by the server).
PRESCRIPTION_VALID_DAYS = 180
ALWAYS_PRESCRIPTION_FORMS = {"injection", "infusion"}
MEDICINE_FORMS = ("tablet", "capsule", "syrup", "drops", "cream", "ointment", "inhaler", "injection", "infusion", "sachet", "solution", "device", "other")

NO_PRESCRIPTION_INGREDIENTS = {
    "paracetamol",
    "oral rehydration salts",
    "ors",
    "glucose",
    "ascorbic acid",
    "vitamin c",
    "calcium carbonate",
    "aluminium hydroxide",
    "magnesium hydroxide",
    "sodium bicarbonate",
    "psyllium husk",
    "isabgol",
    "povidone iodine",
    "menthol",
    "eucalyptus oil",
    "petroleum jelly",
    # not medicines
    "adhesive bandage",
    "cotton gauze",
    "cotton wool",
    "crepe bandage",
    "digital thermometer",
    "face mask",
    "hand sanitiser",
}

CONTROLLED_INGREDIENTS = {
    "alprazolam", "buprenorphine", "clonazepam", "cocaine", "codeine", "diazepam", "ephedrine", "fentanyl",
    "ketamine", "lorazepam", "methadone", "methylphenidate", "midazolam", "morphine", "nitrazepam", "opium",
    "oxycodone", "pentazocine", "pethidine", "phenobarbital", "phenobarbitone", "pseudoephedrine", "secobarbital",
    "tapentadol", "tramadol", "zolpidem",
}  # fmt: skip


def normalize(text: Any) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).split())


def ingredients(generic_name: Any) -> list[str]:
    """'Paracetamol 500 mg + Caffeine' -> ['paracetamol', 'caffeine'] (strengths removed)."""
    found = []
    for part in re.split(r"[+/,;&]|\band\b|\bwith\b", str(generic_name or "").lower()):
        name = re.sub(r"\b\d+(\s\d+)*\s?(mg|mcg|g|ml|iu|units?|percent)?\b", " ", normalize(part))
        name = " ".join(name.split())
        if name:
            found.append(name)
    return found


def _mentions(text: str, terms: Iterable[str]) -> bool:
    padded = f" {text} "
    return any(f" {term} " in padded for term in terms)


def is_controlled(name: Any, generic_name: Any) -> bool:
    return _mentions(normalize(f"{name} | {generic_name}"), CONTROLLED_INGREDIENTS)


def may_sell_without_prescription(generic_name: Any, form: Any) -> bool:
    parts = ingredients(generic_name)
    return bool(parts) and str(form or "").lower() not in ALWAYS_PRESCRIPTION_FORMS and all(p in NO_PRESCRIPTION_INGREDIENTS for p in parts)


def needs_prescription(medicine: dict[str, Any]) -> bool:
    """The only function that decides this. Never trust medicine['prescription_required'] alone."""
    if not may_sell_without_prescription(medicine.get("generic_name"), medicine.get("form")):
        return True
    return medicine.get("prescription_required") is not False


def prescription_is_current(prescription: dict[str, Any]) -> bool:
    written = parse_iso(prescription.get("created_at"))
    return written is not None and india_now() - written <= timedelta(days=PRESCRIPTION_VALID_DAYS)


def _prescribed_texts(prescription: dict[str, Any]) -> list[str]:
    texts = []
    for med in prescription.get("medications") or []:
        raw = " ".join(str(med.get(k) or "") for k in ("name", "generic_name", "medicine_name")) if isinstance(med, dict) else med
        texts.append(normalize(raw))
    return [t for t in texts if t]


def prescription_covers(prescription: dict[str, Any], medicine: dict[str, Any]) -> bool:
    """Does one line of this SMARTCARE prescription name this medicine (by ingredients or by brand)?

    A first check only: the pharmacist still compares medicine, strength and dose before approving.
    """
    parts = ingredients(medicine.get("generic_name"))
    brand = " ".join(w for w in normalize(medicine.get("name")).split() if not w[0].isdigit() and w not in {"demo", "mg", "ml", "mcg", *MEDICINE_FORMS})
    for line in _prescribed_texts(prescription):
        if parts and all(_mentions(line, [p]) for p in parts):
            return True
        if len(brand) >= 4 and _mentions(line, [brand]):
            return True
    return False
