"""Parsing and re-formatting numbers as they appear in financial and statistical tables."""

from __future__ import annotations

import re
from dataclasses import dataclass

DASHES = {"-", "–", "—", "−", "nil", "n/a", "na", "–0–"}
_FOOTNOTE = re.compile(r"(?<=\d)(?:\s*\*+|\s*[a-z]\)?|[¹²³⁴⁵⁶⁷⁸⁹⁰]+)$", re.IGNORECASE)
_CURRENCY = re.compile(r"^(?:[$€£¥₹₨]|rs\.?|pkr|usd|eur|gbp|inr|aed|sar|chf|cad|aud)\s*", re.IGNORECASE)


@dataclass(frozen=True)
class Num:
    value: float | None  # None: blank / not a number
    decimals: int = 0  # digits after the decimal mark, as printed
    raw: str = ""
    dash: bool = False  # printed as a dash (means zero)
    percent: bool = False
    unknown: bool = False  # value lost in extraction; checks that need it are skipped

    @property
    def is_number(self) -> bool:
        return self.value is not None


def parse(raw: str | float | int | None, decimal_comma: bool = False) -> Num:
    """Parse one cell. ``(1,234)`` is -1234, a lone dash is 0, footnote marks are ignored."""
    if raw is None:
        return Num(None, raw="")
    if isinstance(raw, (int, float)):
        s = repr(raw)
        dec = len(s.split(".")[1]) if "." in s and not s.endswith(".0") else 0
        return Num(float(raw), dec, s)
    s = str(raw).strip()
    if not s:
        return Num(None, raw=s)
    if s.lower() in DASHES:
        return Num(0.0, 0, s, dash=True)
    t = s.replace(" ", " ").replace(" ", " ").replace(" ", " ")
    t = re.sub(r"(?:\s*\*+|[¹²³⁴⁵⁶⁷⁸⁹⁰]+)$", "", t).strip()
    neg = False
    if t.startswith("(") and t.endswith(")"):
        neg, t = True, t[1:-1].strip()
    t = _FOOTNOTE.sub("", t)
    pct = t.endswith("%")
    t = t.rstrip("%").strip()
    t = _CURRENCY.sub("", t)
    if t.startswith(("-", "−", "–")):
        neg, t = (not neg), t[1:].strip()
    elif t.startswith("+"):
        t = t[1:].strip()
    if t.endswith("-"):  # trailing minus, as in some ledgers
        neg, t = (not neg), t[:-1]
    if decimal_comma:
        t = t.replace(".", "").replace(" ", "").replace("'", "")
        int_part, _, frac = t.partition(",")
    else:
        t = t.replace(",", "").replace(" ", "").replace("'", "")
        int_part, _, frac = t.partition(".")
    if not int_part and not frac:
        return Num(None, raw=s)
    int_part = int_part or "0"
    if not int_part.isdigit() or (frac and not frac.isdigit()):
        return Num(None, raw=s)
    v = float(f"{int_part}.{frac}" if frac else int_part)
    return Num(-v if neg else v, len(frac), s, percent=pct)


def detect_decimal_comma(cells: list[str]) -> bool:
    """True when the table writes 1.234,56 rather than 1,234.56."""
    euro = sum(1 for c in cells if re.fullmatch(r"\(?-?\d{1,3}(\.\d{3})+(,\d+)?\)?", c.strip()) or
               re.fullmatch(r"\(?-?\d+,\d{1,2}\)?", c.strip()))
    anglo = sum(1 for c in cells if re.fullmatch(r"\(?-?\d{1,3}(,\d{3})+(\.\d+)?\)?", c.strip()) or
                re.fullmatch(r"\(?-?\d+\.\d{1,2}\)?", c.strip()))
    return euro > anglo


def format_like(value: float, like: Num, decimal_comma: bool = False) -> str:
    """Render ``value`` in the style of an existing cell (separators, decimals, parentheses)."""
    raw = like.raw
    paren = raw.strip().startswith("(")
    sep = "." if decimal_comma else ","
    grouped = sep in raw or " " in raw.strip("() ")
    body = f"{abs(value):,.{like.decimals}f}"
    if not grouped:
        body = body.replace(",", "")
    if decimal_comma:
        body = body.replace(",", "\0").replace(".", ",").replace("\0", ".")
    if value < 0:
        return f"({body})" if paren or not raw.strip().startswith("-") else f"-{body}"
    return body


def digits(n: Num, value: float | None = None) -> str:
    v = n.value if value is None else value
    return f"{abs(v):.{n.decimals}f}".replace(".", "") if v is not None else ""


# OCR / keying confusions between digits, roughly by how often they occur in practice
CONFUSABLE = {
    frozenset("38"), frozenset("17"), frozenset("56"), frozenset("08"), frozenset("69"),
    frozenset("49"), frozenset("35"), frozenset("01"), frozenset("27"), frozenset("89"),
}


def explain_edit(old: Num, new_value: float) -> tuple[str, float]:
    """Name the most plausible transcription error turning ``new_value`` into ``old``.

    Returns (description, plausibility in 0..1). Plausibility ranks candidate cells when
    several could explain the same broken totals.
    """
    if old.value is None:
        return "cell is blank in the extraction", 0.6
    if abs(new_value - old.value) < 10 ** -(old.decimals + 1):
        return "no change", 0.0
    if abs(new_value + old.value) < 10 ** -(old.decimals + 1):
        return "sign lost (parentheses or minus dropped)", 0.9
    a, b = digits(old), digits(old, new_value)
    if (new_value < 0) != (old.value < 0) and digits(old, abs(new_value)) != a:
        sign_note, sign_pen = " and sign flipped", 0.6
    else:
        sign_note, sign_pen = "", 1.0
    if len(a) == len(b):
        diff = [i for i in range(len(a)) if a[i] != b[i]]
        if len(diff) == 2 and diff[1] == diff[0] + 1 and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]]:
            return f"adjacent digits swapped ({b[diff[0]]}{b[diff[1]]} → {a[diff[0]]}{a[diff[1]]}){sign_note}", 0.92 * sign_pen
        if len(diff) == 1:
            i = diff[0]
            pair = frozenset((a[i], b[i]))
            if pair in CONFUSABLE:
                return f"digit misread ({b[i]} → {a[i]}, a common OCR confusion){sign_note}", 0.9 * sign_pen
            return f"one digit wrong ({b[i]} → {a[i]}){sign_note}", 0.75 * sign_pen
        if len(diff) == 2 and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]]:
            return f"two digits swapped{sign_note}", 0.6 * sign_pen
    if abs(len(a) - len(b)) == 1:
        longer, shorter = (a, b) if len(a) > len(b) else (b, a)
        for i in range(len(longer)):
            if longer[:i] + longer[i + 1:] == shorter:
                kind = "extra digit" if len(a) > len(b) else "digit dropped"
                return f"{kind}{sign_note}", 0.8 * sign_pen
    if old.value != 0 and new_value != 0:
        ratio = abs(old.value / new_value)
        for k in (10, 100, 1000, 1e6):
            for r in (k, 1 / k):
                if abs(ratio - r) / r < 1e-9:
                    return f"scaled by {r:g} (decimal point or zeros){sign_note}", 0.7 * sign_pen
    return "value does not resemble the expected one (missing or wrong row?)", 0.15
