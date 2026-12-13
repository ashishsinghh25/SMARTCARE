"""Reads the values out of a laboratory report. It extracts; it never fills in.

Rules (owner's brief, section 14):
- A value is called HIGH, LOW or NORMAL only against the reference range printed in the same report.
- A missing unit or range stays missing (None) and the value is marked NOT_COMPARED.
- The plain-language explanations below describe what a test measures. They contain no limits and no
  judgement about this person's value.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any, Optional

HIGH, LOW, NORMAL, NOT_COMPARED = "HIGH", "LOW", "NORMAL", "NOT_COMPARED"
MAX_PARAMETERS = 120

# (name shown, what it measures, other names used in reports). Longer names are tried first, so
# "hdl cholesterol" is never read as "cholesterol".
TESTS: list[tuple[str, str, tuple[str, ...]]] = [
    ("Hemoglobin", "The protein in red blood cells that carries oxygen through the body.", ("hemoglobin", "haemoglobin", "hb", "hgb")),
    ("HbA1c", "Shows the average blood sugar of roughly the last three months.", ("hba1c", "hb a1c", "glycated hemoglobin", "glycated haemoglobin", "glycosylated hemoglobin", "glycosylated haemoglobin")),
    ("White blood cells (WBC)", "Cells that help the body fight infection.", ("wbc", "wbc count", "total wbc count", "white blood cells", "white blood cell count", "total leucocyte count", "total leukocyte count", "tlc")),
    ("Red blood cells (RBC)", "Cells that carry oxygen. The count is read together with hemoglobin.", ("rbc", "rbc count", "total rbc count", "red blood cells", "red blood cell count")),
    ("Platelets", "Small blood cells that help bleeding to stop.", ("platelets", "platelet count", "platelet", "plt")),
    ("Hematocrit (PCV)", "The share of the blood that consists of red blood cells.", ("hematocrit", "haematocrit", "hct", "pcv", "packed cell volume")),
    ("MCV", "The average size of the red blood cells.", ("mcv", "mean corpuscular volume")),
    ("MCH", "The average amount of hemoglobin in one red blood cell.", ("mch", "mean corpuscular hemoglobin", "mean corpuscular haemoglobin")),
    ("MCHC", "How densely hemoglobin is packed in the red blood cells.", ("mchc",)),
    ("RDW", "How much the red blood cells differ in size.", ("rdw", "rdw-cv", "rdw cv")),
    ("Neutrophils", "A type of white blood cell, often the first to react to bacteria.", ("neutrophils", "neutrophil")),
    ("Lymphocytes", "A type of white blood cell that recognises viruses and makes antibodies.", ("lymphocytes", "lymphocyte")),
    ("Monocytes", "White blood cells that clean up germs and damaged cells.", ("monocytes", "monocyte")),
    ("Eosinophils", "White blood cells that take part in allergies and parasite infections.", ("eosinophils", "eosinophil")),
    ("Basophils", "The rarest white blood cells; they take part in allergic reactions.", ("basophils", "basophil")),
    ("ESR", "How fast red blood cells sink. It is a general sign of inflammation.", ("esr", "erythrocyte sedimentation rate")),
    ("C-reactive protein (CRP)", "A protein made by the liver when there is inflammation.", ("crp", "c-reactive protein", "c reactive protein", "hs-crp", "hs crp")),
    ("Fasting glucose", "The sugar in the blood after a night without food.", ("fasting glucose", "fasting blood sugar", "fasting blood glucose", "fasting plasma glucose", "glucose fasting", "glucose (fasting)", "blood sugar fasting", "fbs")),
    ("Glucose after a meal", "The sugar in the blood about two hours after eating.", ("post prandial glucose", "postprandial glucose", "post prandial blood sugar", "glucose pp", "ppbs")),
    ("Random glucose", "The sugar in the blood at any time of the day.", ("random glucose", "random blood sugar", "random blood glucose", "rbs")),
    ("Total cholesterol", "All the cholesterol in the blood. It is read together with HDL and LDL.", ("total cholesterol", "cholesterol total", "cholesterol, total", "serum cholesterol", "cholesterol")),
    ("HDL cholesterol", "Often called the good cholesterol: it carries fat back to the liver.", ("hdl cholesterol", "hdl", "hdl-c", "cholesterol hdl")),
    ("LDL cholesterol", "Often called the bad cholesterol: it can settle in the blood vessels.", ("ldl cholesterol", "ldl", "ldl-c", "cholesterol ldl")),
    ("VLDL cholesterol", "Cholesterol that travels together with triglycerides.", ("vldl cholesterol", "vldl")),
    ("Triglycerides", "The most common type of fat in the blood. It rises after eating.", ("triglycerides", "triglyceride", "serum triglycerides", "tg")),
    ("Creatinine", "A waste product of the muscles that the kidneys remove.", ("creatinine", "serum creatinine")),
    ("Urea", "A waste product from protein that the kidneys remove.", ("urea", "blood urea", "serum urea")),
    ("Blood urea nitrogen (BUN)", "Another way to measure the waste product urea.", ("bun", "blood urea nitrogen")),
    ("eGFR", "An estimate of how well the kidneys filter the blood.", ("egfr", "estimated gfr")),
    ("Uric acid", "A waste product from certain foods and cells; it can form crystals in joints.", ("uric acid", "serum uric acid")),
    ("Sodium", "A salt that controls the water balance of the body.", ("sodium", "serum sodium", "na+")),
    ("Potassium", "A salt that muscles and the heart need to work.", ("potassium", "serum potassium", "k+")),
    ("Chloride", "A salt that belongs to the water and acid balance of the body.", ("chloride", "serum chloride")),
    ("Calcium", "A mineral for bones, muscles and nerves.", ("calcium", "serum calcium", "total calcium")),
    ("TSH", "A hormone from the brain that controls the thyroid gland.", ("tsh", "thyroid stimulating hormone", "thyroid-stimulating hormone")),
    ("Free T4", "A thyroid hormone that sets the pace of the body.", ("free t4", "ft4", "free thyroxine")),
    ("Free T3", "The active thyroid hormone.", ("free t3", "ft3")),
    ("Total T4", "The total amount of the thyroid hormone thyroxine.", ("total t4", "t4", "thyroxine")),
    ("Total T3", "The total amount of the thyroid hormone triiodothyronine.", ("total t3", "t3", "triiodothyronine")),
    ("Total bilirubin", "A yellow substance from old red blood cells that the liver removes.", ("total bilirubin", "bilirubin total", "bilirubin, total", "serum bilirubin", "bilirubin")),
    ("Direct bilirubin", "The part of bilirubin that the liver has already worked on.", ("direct bilirubin", "bilirubin direct", "conjugated bilirubin")),
    ("ALT (SGPT)", "An enzyme from liver cells.", ("sgpt", "alt", "alt (sgpt)", "sgpt (alt)", "sgpt/alt", "alanine aminotransferase", "alanine transaminase")),
    ("AST (SGOT)", "An enzyme from liver and muscle cells.", ("sgot", "ast", "ast (sgot)", "sgot (ast)", "sgot/ast", "aspartate aminotransferase", "aspartate transaminase")),
    ("Alkaline phosphatase (ALP)", "An enzyme from the liver and the bones.", ("alkaline phosphatase", "alp")),
    ("Total protein", "All proteins in the blood together.", ("total protein", "protein total", "serum protein")),
    ("Albumin", "The main protein of the blood, made by the liver.", ("albumin", "serum albumin")),
    ("Vitamin D", "A vitamin for strong bones; the skin makes it in sunlight.", ("vitamin d", "25-oh vitamin d", "25 oh vitamin d", "25-hydroxy vitamin d", "vitamin d (25-oh)")),
    ("Vitamin B12", "A vitamin for nerves and blood cells, found mostly in animal foods.", ("vitamin b12", "vitamin b-12", "b12", "cobalamin")),
    ("Ferritin", "Shows how much iron the body has stored.", ("ferritin", "serum ferritin")),
    ("Iron", "The iron travelling in the blood.", ("iron", "serum iron")),
]

_ALIASES = sorted(((alias, name, meaning) for name, meaning, aliases in TESTS for alias in aliases), key=lambda a: -len(a[0]))
GLOSSARY = {name: meaning for name, meaning, _ in TESTS}

_NUM = r"\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?"
# Units as laboratories print them. Anything else is not accepted as a unit.
_UNIT = (
    r"(?:x\s*)?10\s*(?:\^|\*)?\s*[369]\s*/\s*(?:u|µ|μ)?l|"
    r"(?:lakhs?|thousands?|millions?|mill?)\s*/?\s*(?:cu\.?\s*mm|cumm|mm3|(?:u|µ|μ)l)|"
    r"(?:cells?|million|mill)?\s*/\s*(?:cu\.?\s*mm|cumm|mm3|mm³|(?:u|µ|μ)l|mcl)|"
    r"ml/min(?:/1\.73\s*m(?:2|²))?|"
    r"(?:g|gm|gms|mg|mcg|ug|µg|μg|ng|pg|meq|mmol|umol|µmol|μmol|nmol|pmol|iu|miu|uiu|µiu|μiu|u|ku)\s*/\s*(?:dl|l|ml|100\s*ml|mol)|"
    r"mm\s*/\s*(?:1st\s*)?(?:hr|hour|h)|mm/hr|g%|gm%|%|fl|pg|sec|seconds|ratio"
)
_RANGE = re.compile(
    rf"(?P<low>{_NUM})\s*(?:-|–|—|to)\s*(?P<high>{_NUM})"
    rf"|(?P<op><=|>=|≤|≥|<|>|up\s*to|upto|less\s+than|below|more\s+than|greater\s+than|above)\s*(?P<limit>{_NUM})",
    re.I,
)
_VALUE = re.compile(rf"^\s*(?:[:=|]|\-(?=\s))?\s*(?P<sign>[<>])?\s*(?P<value>{_NUM})(?P<rest>.*)$", re.S)
_UNIT_AT_START = re.compile(rf"^\s*(?P<unit>{_UNIT})(?![a-z])", re.I)
_PRINTED_FLAG = re.compile(r"^\s*[\[(*]?\s*(?P<flag>high|low|h|l)\s*[\])*]?(?=\s|$)", re.I)
_LABEL = re.compile(r"^[A-Za-z][A-Za-z0-9 .,()/%+\-]{1,60}$")
_NOT_A_TEST = re.compile(r"\b(age|date|page|phone|mobile|tel|id|no|number|pin|reg|bill|room|bed|sex|gender|time|address|sample|patient|name|weight|height|dob|ref|reference|interpretation|note|stage|grade|risk|desirable|borderline|optimal|deficien\w*|sufficien\w*|diabet\w*|pre-?diabet\w*|adults?|child\w*|male|female|men|women)\b", re.I)


def _number(text: str) -> float:
    return float(text.replace(",", ""))


def _known_test(label: str) -> Optional[tuple[str, str, int]]:
    """(name, meaning, end position) when the line starts with a known test name."""
    low = label.lower()
    for alias, name, meaning in _ALIASES:
        match = re.match(rf"\s*(?:serum\s+|s\.\s*|plasma\s+)?{re.escape(alias)}(?![a-z0-9])", low)
        if match:
            return name, meaning, match.end()
    return None


def _read_range(text: str) -> Optional[dict[str, Any]]:
    match = _RANGE.search(text)
    if not match:
        return None
    if match.group("low"):
        low, high = _number(match.group("low")), _number(match.group("high"))
        if high <= low:
            return None
        return {"low": low, "high": high, "text": f"{match.group('low')} - {match.group('high')}", "span": match.span()}
    op = re.sub(r"\s+", " ", match.group("op").lower())
    limit = _number(match.group("limit"))
    upper = op in {"<", "<=", "≤", "up to", "upto", "less than", "below"}
    inclusive = op in {"<=", ">=", "≤", "≥", "up to", "upto"}
    return {
        "low": None if upper else limit,
        "high": limit if upper else None,
        "inclusive": inclusive,
        "text": f"{'up to' if upper and inclusive else 'below' if upper else 'at least' if inclusive else 'above'} {match.group('limit')}",
        "span": match.span(),
    }


def compare(value: float, reference: Optional[dict[str, Any]]) -> str:
    if not reference:
        return NOT_COMPARED
    low, high, inclusive = reference.get("low"), reference.get("high"), reference.get("inclusive", True)
    if low is not None and (value < low or (not inclusive and value == low)):
        return LOW
    if high is not None and (value > high or (not inclusive and value == high)):
        return HIGH
    return NORMAL


def _parse_line(line: str) -> Optional[dict[str, Any]]:
    line = re.sub(r"[\t ]+", " ", line).strip(" |")
    if not line or len(line) > 240:
        return None
    known = _known_test(line)
    if known:
        name, meaning, end = known
        # "Hemoglobin (Photometry) : 12.1": a method in brackets may follow the name.
        tail = re.sub(r"^\s*(?:,?\s*(?:serum|plasma|blood|whole blood|edta|total|count|level|direct))*\s*(?:\([^)]{0,40}\))?", "", line[end:], flags=re.I)
    else:
        first_number = re.search(rf"(?<![A-Za-z0-9])(?:{_NUM})(?![A-Za-z0-9])", line)
        if not first_number:
            return None
        name = line[: first_number.start()].strip(" :=|-*.")
        if not _LABEL.match(name) or _NOT_A_TEST.search(name) or len(name.split()) > 6:
            return None
        meaning, tail = None, line[first_number.start():]

    found = _VALUE.match(tail)
    if not found or found.group("sign"):
        return None  # "<0.01" is not a number that can be compared safely
    rest = found.group("rest")
    if re.match(r"^\s*[/.:\-]\s*\d", rest) and not re.match(rf"^\s+-?\s*(?:{_NUM})\s*(?:-|–|—|to)\s*(?:{_NUM})", rest):
        return None  # a date, a time, a ratio such as 120/80, or a bare range without a result

    unit = None
    printed = None
    for _ in range(2):  # the flag may be printed before or after the unit
        flag = _PRINTED_FLAG.match(rest)
        if flag and printed is None:
            printed = HIGH if flag.group("flag").lower().startswith("h") else LOW
            rest = rest[flag.end():]
        unit_match = _UNIT_AT_START.match(rest)
        if unit_match and unit is None:
            unit = re.sub(r"\s+", " ", unit_match.group("unit").strip())
            rest = rest[unit_match.end():]
    reference = _read_range(rest)
    if reference and unit is None:  # columns in the order value, range, unit
        after = _UNIT_AT_START.match(rest[reference["span"][1]:].lstrip(" )]"))
        if after:
            unit = re.sub(r"\s+", " ", after.group("unit").strip())
    if not known and not (reference and unit):
        return None  # an unknown name counts only when the line clearly looks like a result

    value = _number(found.group("value"))
    return {
        "test_name": name,
        "extracted_value": value,
        "unit": unit,
        "reference_range": f"{reference['text']}{f' {unit}' if unit else ''}" if reference else None,
        "flagged_result": compare(value, reference),
        "printed_flag": printed,
        "explanation": meaning,
        "source_line": re.sub(r"\s+", " ", line)[:200],
    }


_DATE_VALUE = r"(\d{1,2})[\s./-]+(\d{1,2}|[A-Za-z]{3,9})[\s.,/-]+(\d{4})"
_DATE_LABELS = (r"report(?:ed)?(?:\s+date|\s+on)?", r"date\s+of\s+report", r"collect(?:ed|ion)(?:\s+date|\s+on)?", r"sample\s+date", r"registered(?:\s+on)?", r"date")
_MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}


def _report_date(text: str) -> Optional[str]:
    for label in _DATE_LABELS:
        for match in re.finditer(rf"\b{label}\b\s*(?:&\s*time)?\s*[:\-]?\s*{_DATE_VALUE}", text, re.I):
            day, month, year = match.groups()[-3:]
            number = int(month) if month.isdigit() else _MONTHS.get(month[:3].lower(), 0)
            try:
                found = date(int(year), number, int(day))
            except ValueError:
                continue
            if date(1990, 1, 1) <= found <= date.today():
                return found.isoformat()
    return None


def _laboratory(lines: list[str]) -> Optional[str]:
    for line in lines[:15]:
        clean = re.sub(r"\s+", " ", line).strip(" |:-")
        clean = re.sub(r"^(?:laboratory|lab|name of (?:the )?lab(?:oratory)?)\s*:\s*", "", clean, flags=re.I)
        if 4 <= len(clean) <= 90 and re.search(r"\b(labs?|laborator\w+|diagnostics?|patholog\w+|hospitals?|scans?)\b", clean, re.I):
            if not re.search(r"\b(report|department of|ref(?:erred)?\b|results?)\b", clean, re.I):
                return clean
    return None


def parse_report(text: str) -> dict[str, Any]:
    """Everything that could be read, and nothing that could not."""
    lines = [line for line in text.splitlines() if line.strip()]
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for line in lines:
        # "Hemoglobin: 10.5 g/dL, WBC: 6500" on one line: split only where a new known name starts.
        parts = [line]
        if len(re.findall(r"[,;]\s+[A-Za-z]", line)):
            pieces = re.split(r"[,;]\s+(?=[A-Za-z])", line)
            if sum(1 for p in pieces if _known_test(p)) > 1:
                parts = pieces
        for part in parts:
            item = _parse_line(part)
            if item and item["test_name"].lower() not in seen and len(items) < MAX_PARAMETERS:
                seen.add(item["test_name"].lower())
                items.append(item)
    return {"parameters": items, "report_date": _report_date(text), "laboratory": _laboratory(lines)}
