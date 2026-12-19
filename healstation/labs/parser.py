"""Reads lab results out of report text with rules (PDF-03).

A result is kept only when a known test name starts a line (or table row) and a number follows it. Nothing is
guessed: every value is a substring of ``source_text``, and a value that is not plausible for its test is
counted as skipped rather than kept (an OCR slip such as "71" for "7.1" must never become a result).
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import date

from healstation.labs.catalogue import CATALOGUE, Test, norm_unit, normalise_name, to_canonical

_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
# 1,50,000 and 11,200 group thousands; 7,1 is a decimal comma
_NUMBER = r"\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+,\d{1,2}(?![\d,])|\d+(?:\.\d+)?"
_VALUE = re.compile(rf"^\s*(?P<qual>[<>≤≥]=?)?\s*(?P<num>{_NUMBER})")
_RANGE = re.compile(rf"(?P<lo>{_NUMBER})\s*(?:-|–|—|to)\s*(?P<hi>{_NUMBER})")
_UPPER = re.compile(rf"(?:<=?|≤|up\s*to|upto|less\s+than|below)\s*(?P<hi>{_NUMBER})", re.I)
_LOWER = re.compile(rf"(?:>=?|≥|more\s+than|above)\s*(?P<lo>{_NUMBER})", re.I)
_UNIT = re.compile(
    r"""^\s*(?P<unit>
        (?:[x×]?\s?10\s?\^?\s?[0-9³*e]+\s?/\s?[µμu]?\s?[lL]) |
        (?:[A-Za-zµμ]+\.?\s?/\s?[A-Za-zµμ.0-9³]+) |
        (?:/\s?[A-Za-zµμ.0-9³]+) |
        %|[A-Za-zµμ]+%?
    )""",
    re.X,
)
_MARKER = re.compile(r"(?<![\w/])(?P<m>H|L|HIGH|LOW|CRITICAL|ABNORMAL|\*|↑|↓)(?![\w/])", re.I)
_LEADING_NOISE = re.compile(r"^\s*(?:\d{1,2}\s*[.)]\s+)?")
_FILLER = re.compile(r"^\s*(?:level|count|value|result|test|estimation|fasting|random|post\s*prandial|pp)\b\s*", re.I)
_PAREN = re.compile(r"^\s*[(\[][^)\]]{0,40}[)\]]\s*")


@dataclass
class LabResult:
    key: str
    test: str  # the name as printed
    value: float
    value_text: str  # exactly as printed
    unit: str  # as printed ("" if none)
    ref_low: float | None
    ref_high: float | None
    ref_text: str | None  # the range exactly as printed, e.g. "12.0–15.5" or "<0.04"
    flag: str | None  # "high" | "low" | "normal" | None (unknown)
    flag_source: str | None  # "report_marker" | "report_range" | None
    page: int
    source_text: str
    canonical_value: float | None = None
    canonical_unit: str | None = None
    qualifier: str | None = None  # "<" or ">" when the report prints "<0.5"
    unit_assumed: bool = False
    verify: bool = False  # read from a low-confidence scan: a person should check the number
    ocr: bool = False


@dataclass
class LabReport:
    results: list[LabResult] = field(default_factory=list)
    report_date: str | None = None  # ISO date
    date_source: str | None = None  # the kind of date it is: "reported" | "collected" | "other"
    skipped: int = 0  # lines that named a test but whose number was not usable

    def as_dict(self) -> dict:
        return {
            "report_date": self.report_date,
            "date_source": self.date_source,
            "skipped": self.skipped,
            "results": [asdict(r) for r in self.results],
        }


def _number(text: str) -> float:
    if re.fullmatch(r"\d+,\d{1,2}", text):
        return float(text.replace(",", "."))
    return float(text.replace(",", ""))


def _alias_table() -> list[tuple[re.Pattern, Test]]:
    entries = []
    for test in CATALOGUE:
        for alias in (*test.aliases, *test.aliases_native):
            words = normalise_name(alias)
            pattern = re.compile(
                r"^" + r"[\W_]*".join(re.escape(w) for w in words.split()) + r"(?![\w\u0900-\u097F])", re.I
            )
            entries.append((pattern, test, len(words)))
    entries.sort(key=lambda e: -e[2])  # the longest spelling wins ("haemoglobin a1c" before "haemoglobin")
    return [(pattern, test) for pattern, test, _ in entries]


_ALIASES = _alias_table()
_PREFIX = re.compile(r"^(?:s|sr|serum|blood|plasma|total|estimated)\b[\s.:\-]*", re.I)


def _match_name(line: str) -> tuple[Test, str, str] | None:
    """(test, name as printed, rest of line) when the line starts with a known test."""
    text = _LEADING_NOISE.sub("", line)
    for _ in range(2):
        for pattern, test in _ALIASES:
            found = pattern.match(text)
            if found:
                return test, text[: found.end()].strip(), text[found.end() :]
        stripped = _PREFIX.sub("", text, count=1)
        if stripped == text:
            break
        text = stripped
    return None


_SEPARATORS = " :-–—=|\t.,)]"  # a closing bracket is what is left when an alias ate "(Hb"


def _after_name(rest: str) -> str:
    """Drop separators, a parenthetical such as "(Random)" and filler words between the name and the number."""
    rest = rest.lstrip(_SEPARATORS)
    for _ in range(3):
        before = rest
        rest = _PAREN.sub("", rest, count=1).lstrip(_SEPARATORS)
        rest = _FILLER.sub("", rest, count=1).lstrip(_SEPARATORS)
        if rest == before:
            break
    return rest


def _read_unit(test: Test, text: str) -> tuple[str, str]:
    """(unit as printed, the rest). Tries one and, for split units such as 'Lakhs /cumm', two words."""
    found = _UNIT.match(text)
    if not found:
        return "", text
    unit = found.group("unit").strip().rstrip(".")  # "mmol/L." at the end of a sentence
    rest = text[found.end() :]
    if norm_unit(unit) not in test.factors and not unit.startswith("/"):
        more = _UNIT.match(rest)
        if more and norm_unit(unit + more.group("unit")) in test.factors:
            unit = f"{unit} {more.group('unit').strip()}"
            rest = rest[more.end() :]
    return unit, rest


def _guess_unit(test: Test, value: float) -> str | None:
    """What a unit-less number most plausibly is. Always flagged as assumed."""
    if test.guess_unit is not None:
        return test.guess_unit
    if test.key == "glucose":
        return "mmol/L" if value <= 40 else "mg/dL"
    if test.key == "platelets":
        return "lakh/cumm" if value < 10 else ("10^3/uL" if value < 1000 else "/cumm")
    if test.key == "wbc":
        return "10^3/uL" if value < 100 else "/cumm"
    return None


def _flag(value: float, low: float | None, high: float | None, marker: str | None) -> tuple[str | None, str | None]:
    if marker:
        marker = marker.upper()
        if marker in {"H", "HIGH", "↑"}:
            return "high", "report_marker"
        if marker in {"L", "LOW", "↓"}:
            return "low", "report_marker"
        if marker in {"CRITICAL", "ABNORMAL", "*"}:
            computed = _computed_flag(value, low, high)
            return (computed if computed not in (None, "normal") else "abnormal"), "report_marker"
    computed = _computed_flag(value, low, high)
    return (computed, "report_range") if computed else (None, None)


def _computed_flag(value: float, low: float | None, high: float | None) -> str | None:
    if low is None and high is None:
        return None
    if low is not None and value < low:
        return "low"
    if high is not None and value > high:
        return "high"
    return "normal"


def parse_line(test: Test, name: str, rest: str, page: int, source: str) -> LabResult | None | str:
    """A LabResult, ``None`` when the line is not a result, or ``"skipped"`` when a number was there but unusable."""
    text = _after_name(rest)
    value_match = _VALUE.match(text)
    if not value_match:
        return None
    value_text = value_match.group("num")
    value = _number(value_text)
    tail = text[value_match.end() :]
    unit, after_unit = _read_unit(test, tail)
    if name.lower().strip(" .") in _SHORT_NAMES and norm_unit(unit) not in test.factors:
        return None
    assumed = False
    if not unit or (unit and test.factors and norm_unit(unit) not in test.factors and test.key != "troponin"):
        guess = _guess_unit(test, value) if not unit else None
        if guess is not None:
            unit, after_unit, assumed = guess, tail, True
    canonical = to_canonical(test, value, unit) if (unit is not None and test.key != "troponin") else None
    if test.key == "troponin":
        canonical = None
        lo_ok, hi_ok = test.plausible
        if not lo_ok <= value <= hi_ok:
            return "skipped"
    elif canonical is not None:
        low, high = test.plausible
        if not low <= canonical[0] <= high:
            return "skipped"

    ref_low = ref_high = None
    ref_text = None
    window = after_unit[:80]
    ranged = _RANGE.search(window)
    if ranged:
        ref_low, ref_high = _number(ranged.group("lo")), _number(ranged.group("hi"))
        ref_text = f"{ranged.group('lo')}–{ranged.group('hi')}"
        if ref_low > ref_high:
            ref_low = ref_high = ref_text = None
    else:
        upper, lower = _UPPER.search(window), _LOWER.search(window)
        if upper:
            ref_high = _number(upper.group("hi"))
            ref_text = f"<{upper.group('hi')}"
        if lower:
            ref_low = _number(lower.group("lo"))
            ref_text = f">{lower.group('lo')}"
    marker_text = _RANGE.sub(" ", window)
    marker = _MARKER.search(marker_text)
    flag, source_kind = _flag(value, ref_low, ref_high, marker.group("m") if marker else None)
    return LabResult(
        key=test.key,
        test=name,
        value=value,
        value_text=value_text,
        unit=unit,
        ref_low=ref_low,
        ref_high=ref_high,
        ref_text=ref_text,
        flag=flag,
        flag_source=source_kind,
        page=page,
        source_text=source.strip()[:300],
        canonical_value=round(canonical[0], 4) if canonical else None,
        canonical_unit=canonical[1] if canonical else None,
        qualifier=value_match.group("qual"),
        unit_assumed=assumed,
    )


_SEPARATOR = re.compile(r"\s*[;|]\s*|[,:]\s+")
_SHORT_NAMES = {"k", "na"}  # one- and two-letter symbols: accepted only with a printed, convertible unit


def _segments(line: str) -> list[str]:
    """Split "Hb 7.2 g/dL, K 6.9 mmol/L" into two rows, but only where a known test name follows the separator."""
    pieces, start = [], 0
    for found in _SEPARATOR.finditer(line):
        if _match_name(line[found.end() :]):
            pieces.append(line[start : found.start()])
            start = found.end()
    pieces.append(line[start:])
    return [piece for piece in pieces if piece.strip()]


def parse_page(text: str, page: int) -> tuple[list[LabResult], int]:
    lines = [segment for line in text.translate(_DIGITS).splitlines() for segment in _segments(line)]
    results: list[LabResult] = []
    skipped = 0
    for index, line in enumerate(lines):
        named = _match_name(line)
        if not named:
            continue
        test, name, rest = named
        source = line
        outcome = parse_line(test, name, rest, page, line)
        bare = (
            isinstance(outcome, LabResult) and not outcome.unit and outcome.ref_low is None and outcome.ref_high is None
        )
        if outcome is None or bare:
            # a table whose cells were extracted one per line: join the next few lines until another test starts
            joined = [line]
            for follower in lines[index + 1 : index + 4]:
                if _match_name(follower):
                    break
                joined.append(follower)
            if len(joined) > 1:
                source = " ".join(joined)
                retry = parse_line(test, name, rest + " " + " ".join(joined[1:]), page, source)
                if isinstance(retry, LabResult) or retry == "skipped":
                    outcome = retry
        if outcome == "skipped":
            skipped += 1
        elif isinstance(outcome, LabResult):
            results.append(outcome)
    return results, skipped


_MONTHS = {
    m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)
}
_DATE_NUMERIC = re.compile(r"\b(\d{1,2})\s*[/\-.]\s*(\d{1,2})\s*[/\-.]\s*(\d{4}|\d{2})\b")
_DATE_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_DATE_TEXT = re.compile(
    r"\b(\d{1,2})[\s\-]*(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[\s\-,.]*(\d{4}|\d{2})\b", re.I
)
_DATE_KEYS = (
    ("reported", re.compile(r"report(?:ed)?\s*(?:date|on)?|released|authori[sz]ed|printed", re.I)),
    ("collected", re.compile(r"collect|sample|specimen|received|registered|drawn", re.I)),
    ("other", re.compile(r"date|dated", re.I)),
)


def _build_date(year: int, month: int, day: int) -> date | None:
    year = 2000 + year if year < 100 else year
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _dates_in(line: str) -> list[date]:
    found: list[date] = []
    for m in _DATE_ISO.finditer(line):
        found.append(_build_date(int(m[1]), int(m[2]), int(m[3])))
    for m in _DATE_TEXT.finditer(line):
        found.append(_build_date(int(m[3]), _MONTHS[m[2][:3].lower()], int(m[1])))
    for m in _DATE_NUMERIC.finditer(line):
        found.append(_build_date(int(m[3]), int(m[2]), int(m[1])))  # Indian reports write day first
    return [d for d in found if d]


def find_report_date(pages: list[str], today: date | None = None) -> tuple[str | None, str | None]:
    """The report's own date: a "reported" date wins over a "collected" one, which wins over any date."""
    today = today or date.today()
    best: tuple[int, date, str] | None = None
    for text in pages:
        for line in text.translate(_DIGITS).splitlines():
            for rank, (kind, pattern) in enumerate(_DATE_KEYS):
                if not pattern.search(line):
                    continue
                for found in _dates_in(line):
                    if not (date(2000, 1, 1) <= found <= today):  # an OCR slip or a future date is not a report date
                        continue
                    if best is None or rank < best[0] or (rank == best[0] and found > best[1] and kind == "other"):
                        best = (rank, found, kind)
                break
    return (best[1].isoformat(), best[2]) if best else (None, None)


def parse_report(pages: list, today: date | None = None, low_confidence: float = 60.0) -> LabReport:
    """``pages``: objects with ``number``, ``text``, ``source`` ("text" | "ocr") and ``confidence``."""
    report = LabReport()
    seen: set[tuple] = set()
    for page in pages:
        results, skipped = parse_page(page.text, page.number)
        report.skipped += skipped
        for result in results:
            identity = (result.key, result.value, result.unit.lower())
            if identity in seen:
                continue
            seen.add(identity)
            if page.source == "ocr":
                result.ocr = True
                result.verify = (page.confidence or 0) < low_confidence
            report.results.append(result)
    report.report_date, report.date_source = find_report_date([p.text for p in pages], today)
    return report
