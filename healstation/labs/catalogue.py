"""The tests the parser knows, with spellings, canonical units and unit conversions.

Only tests listed here are ever extracted (PDF-03): a value is kept because the report names a known test
next to it, never because a model guessed. Every conversion is a published constant.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Test:
    key: str
    names: dict[str, str]  # display names: en / hi / mr
    aliases: tuple[str, ...]  # spellings found on reports, lower case
    unit: str  # canonical unit
    factors: dict[str, float]  # normalised printed unit -> multiplier to the canonical unit
    plausible: tuple[float, float]  # canonical range a real result falls in; outside it the line is not trusted
    guess_unit: str | None = None  # printed unit assumed when the report prints none (flagged as assumed)
    decimals: int = 1
    aliases_native: tuple[str, ...] = field(default_factory=tuple)


def norm_unit(unit: str) -> str:
    """Compare units regardless of case, spacing, dots and the many spellings of micro and cubed."""
    text = unit.lower().replace("µ", "u").replace("μ", "u").replace("³", "3").replace("×", "x")
    text = re.sub(r"[\s.^()\[\]]", "", text)
    text = text.replace("lakhs", "lakh").replace("cu.mm", "cumm").replace("mm3", "cumm").replace("cmm", "cumm")
    return text


# per-µL conversions shared by platelets and white cells
_PER_UL = {
    "/ul": 1,
    "/cumm": 1,
    "/cmm": 1,
    "cells/ul": 1,
    "cells/cumm": 1,
    "/mm3": 1,
    "10e3/ul": 1_000,
    "10*3/ul": 1_000,
    "x103/ul": 1_000,
    "103/ul": 1_000,
    "x10e3/ul": 1_000,
    "thou/ul": 1_000,
    "k/ul": 1_000,
    "x109/l": 1_000,
    "109/l": 1_000,
    "10e9/l": 1_000,
    "10*9/l": 1_000,
    "x10e9/l": 1_000,
    "lakh/ul": 100_000,
    "lakh/cumm": 100_000,
    "lakh/mm3": 100_000,
    "lakh/cmm": 100_000,
    "lac/cumm": 100_000,
    "lac/ul": 100_000,
    "x105/ul": 100_000,
    "10e5/ul": 100_000,
    "x10e5/ul": 100_000,
}

_HB = {"g/dl": 1, "gm/dl": 1, "gms/dl": 1, "gm%": 1, "g%": 1, "gms%": 1, "g/l": 0.1}
_MG_DL_GLUCOSE = {"mg/dl": 1, "mg%": 1, "mmol/l": 18.0182, "mmol/litre": 18.0182}
_CREATININE = {"mg/dl": 1, "mg%": 1, "umol/l": 1 / 88.4, "micromol/l": 1 / 88.4}
_CALCIUM = {"mg/dl": 1, "mg%": 1, "mmol/l": 4.008}
_MMOL = {"mmol/l": 1, "meq/l": 1, "mmol/litre": 1, "meq/litre": 1}
_LACTATE = {"mmol/l": 1, "mg/dl": 1 / 9.008}
_UREA = {"mg/dl": 1, "mmol/l": 6.006}
_BILIRUBIN = {"mg/dl": 1, "mg%": 1, "umol/l": 1 / 17.1}
_ENZYME = {"u/l": 1, "iu/l": 1, "iu/litre": 1, "u/litre": 1}
_PERCENT = {"%": 1, "percent": 1}
_NONE = {"": 1}

CATALOGUE: tuple[Test, ...] = (
    Test(
        "potassium",
        {"en": "Potassium", "hi": "पोटैशियम", "mr": "पोटॅशियम"},
        ("potassium", "k+", "k", "serum k", "s k", "sr potassium"),
        "mmol/L",
        _MMOL,
        (0.5, 15),
        "mmol/L",
        aliases_native=("पोटैशियम", "पोटेशियम", "पोटॅशियम"),
    ),
    Test(
        "sodium",
        {"en": "Sodium", "hi": "सोडियम", "mr": "सोडियम"},
        ("sodium", "na+", "na", "serum sodium", "sr sodium"),
        "mmol/L",
        _MMOL,
        (80, 200),
        "mmol/L",
        aliases_native=("सोडियम",),
    ),
    Test(
        "glucose",
        {"en": "Blood glucose", "hi": "रक्त शर्करा", "mr": "रक्तातील साखर"},
        (
            "glucose",
            "blood glucose",
            "blood sugar",
            "random blood sugar",
            "fasting blood sugar",
            "post prandial blood sugar",
            "rbs",
            "fbs",
            "ppbs",
            "pp blood sugar",
            "random glucose",
            "fasting glucose",
            "plasma glucose",
            "sugar",
        ),
        "mg/dL",
        _MG_DL_GLUCOSE,
        (10, 2000),
        None,
        0,
        aliases_native=("ब्लड शुगर", "रक्त शर्करा", "ग्लूकोज", "रक्तातील साखर"),
    ),
    Test(
        "haemoglobin",
        {"en": "Haemoglobin", "hi": "हीमोग्लोबिन", "mr": "हिमोग्लोबिन"},
        ("haemoglobin", "hemoglobin", "hb", "hgb", "haemoglobin hb", "hemoglobin hb"),
        "g/dL",
        _HB,
        (1, 25),
        "g/dL",
        aliases_native=("हीमोग्लोबिन", "हिमोग्लोबिन", "हिमोग्लोबीन"),
    ),
    Test(
        "platelets",
        {"en": "Platelets", "hi": "प्लेटलेट", "mr": "प्लेटलेट"},
        ("platelet count", "platelets", "platelet", "plt", "plt count", "platelet count plt"),
        "/µL",
        _PER_UL,
        (1_000, 5_000_000),
        None,
        0,
        aliases_native=("प्लेटलेट", "प्लेटलेट्स"),
    ),
    Test(
        "wbc",
        {"en": "White cells", "hi": "श्वेत रक्त कोशिकाएं", "mr": "पांढऱ्या पेशी"},
        (
            "total wbc count",
            "wbc count",
            "wbc",
            "total leucocyte count",
            "total leukocyte count",
            "total leucocytes count",
            "total white cell count",
            "tlc",
            "leucocyte count",
            "leukocyte count",
        ),
        "/µL",
        _PER_UL,
        (100, 500_000),
        None,
        0,
        aliases_native=("डब्ल्यूबीसी", "श्वेत रक्त कोशिका"),
    ),
    Test(
        "creatinine",
        {"en": "Creatinine", "hi": "क्रिएटिनिन", "mr": "क्रिएटिनिन"},
        ("creatinine", "serum creatinine", "s creatinine", "sr creatinine"),
        "mg/dL",
        _CREATININE,
        (0.1, 30),
        "mg/dL",
        2,
        aliases_native=("क्रिएटिनिन", "क्रिएटीनिन"),
    ),
    Test(
        "calcium",
        {"en": "Calcium", "hi": "कैल्शियम", "mr": "कॅल्शियम"},
        ("calcium", "serum calcium", "total calcium", "s calcium"),
        "mg/dL",
        _CALCIUM,
        (2, 25),
        "mg/dL",
        aliases_native=("कैल्शियम", "कॅल्शियम"),
    ),
    Test(
        "bicarbonate",
        {"en": "Bicarbonate", "hi": "बाइकार्बोनेट", "mr": "बायकार्बोनेट"},
        ("bicarbonate", "hco3", "serum bicarbonate", "total co2"),
        "mmol/L",
        _MMOL,
        (2, 60),
        "mmol/L",
    ),
    Test(
        "lactate",
        {"en": "Lactate", "hi": "लैक्टेट", "mr": "लॅक्टेट"},
        ("lactate", "lactic acid", "blood lactate", "serum lactate"),
        "mmol/L",
        _LACTATE,
        (0.1, 40),
        "mmol/L",
    ),
    Test(
        "inr",
        {"en": "INR", "hi": "आईएनआर", "mr": "आयएनआर"},
        ("inr", "pt inr", "inr value", "international normalised ratio", "international normalized ratio"),
        "",
        _NONE,
        (0.5, 20),
        "",
        2,
    ),
    Test(
        "troponin",
        {"en": "Troponin", "hi": "ट्रोपोनिन", "mr": "ट्रोपोनिन"},
        ("troponin i", "troponin t", "troponin", "trop i", "trop t", "hs troponin", "hs troponin i", "hs troponin t"),
        "",  # assays differ by 1000×: judged against the report's own upper limit, never converted
        {},
        (0, 1_000_000),
        None,
        2,
        aliases_native=("ट्रोपोनिन",),
    ),
    Test(
        "hba1c",
        {"en": "HbA1c", "hi": "एचबीए1सी", "mr": "एचबीए1सी"},
        (
            "hba1c",
            "haemoglobin a1c",
            "hemoglobin a1c",
            "glycosylated haemoglobin",
            "glycated haemoglobin",
            "glycosylated hemoglobin",
            "hb a1c",
        ),
        "%",
        _PERCENT,
        (3, 20),
        "%",
    ),
    Test(
        "urea",
        {"en": "Urea", "hi": "यूरिया", "mr": "युरिया"},
        ("urea", "blood urea", "serum urea", "b urea"),
        "mg/dL",
        _UREA,
        (3, 600),
        "mg/dL",
        0,
        aliases_native=("यूरिया", "युरिया"),
    ),
    Test(
        "bilirubin",
        {"en": "Total bilirubin", "hi": "कुल बिलीरुबिन", "mr": "एकूण बिलिरुबिन"},
        ("total bilirubin", "bilirubin total", "bilirubin", "serum bilirubin"),
        "mg/dL",
        _BILIRUBIN,
        (0.1, 60),
        "mg/dL",
    ),
    Test(
        "ast",
        {"en": "AST (SGOT)", "hi": "एएसटी (एसजीओटी)", "mr": "एएसटी (एसजीओटी)"},
        ("ast", "sgot", "ast sgot", "sgot ast"),
        "U/L",
        _ENZYME,
        (1, 10_000),
        "U/L",
        0,
    ),
    Test(
        "alt",
        {"en": "ALT (SGPT)", "hi": "एएलटी (एसजीपीटी)", "mr": "एएलटी (एसजीपीटी)"},
        ("alt", "sgpt", "alt sgpt", "sgpt alt"),
        "U/L",
        _ENZYME,
        (1, 10_000),
        "U/L",
        0,
    ),
)

BY_KEY = {test.key: test for test in CATALOGUE}


def name_in(key: str, language: str) -> str:
    return BY_KEY[key].names.get(language) or BY_KEY[key].names["en"]


def normalise_name(text: str) -> str:
    """Lower-case, drop punctuation (keeping + for K+ and Na+) and collapse spaces."""
    text = re.sub(r"[^\w+\u0900-\u097F]+", " ", text.lower().replace("_", " "))
    return re.sub(r"\s+", " ", text).strip()


def to_canonical(test: Test, value: float, printed_unit: str) -> tuple[float, str] | None:
    """The value in the canonical unit, or None when the unit is not one we can convert."""
    if test.key == "troponin":
        return None
    factor = test.factors.get(norm_unit(printed_unit))
    if factor is None:
        return None
    return value * factor, test.unit
