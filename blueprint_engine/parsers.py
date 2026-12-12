"""Exact rational parsers for architectural/engineering scales and dimension strings.

Pure Python standard library (`fractions.Fraction` + `re`); zero floating-point arithmetic.
"""
from __future__ import annotations

import re
from fractions import Fraction
from typing import Any

# Strict unreduced architectural scale fractions: (whole, num, den) -> (canonical, paper_in / real_in).
# Prevents misread fractions such as '3/6' from silently reducing to 1/2".
EXACT_UNREDUCED_SCALES: dict[tuple[int, int, int], tuple[str, Fraction]] = {
    (0, 1, 16): ('1/16"=1\'-0"', Fraction(1, 192)),
    (0, 3, 32): ('3/32"=1\'-0"', Fraction(1, 128)),
    (0, 1, 8): ('1/8"=1\'-0"', Fraction(1, 96)),
    (0, 3, 16): ('3/16"=1\'-0"', Fraction(1, 64)),
    (0, 1, 4): ('1/4"=1\'-0"', Fraction(1, 48)),
    (0, 3, 8): ('3/8"=1\'-0"', Fraction(1, 32)),
    (0, 1, 2): ('1/2"=1\'-0"', Fraction(1, 24)),
    (0, 3, 4): ('3/4"=1\'-0"', Fraction(1, 16)),
    (1, 1, 2): ('1-1/2"=1\'-0"', Fraction(1, 8)),
}

# Standard architectural imperial and civil/engineering metric scales (canonical -> exact Fraction).
STANDARD_ARCH_SCALES_Q: tuple[tuple[str, Fraction], ...] = (
    ('1/16"=1\'-0"', Fraction(1, 192)),
    ('3/32"=1\'-0"', Fraction(1, 128)),
    ('1/8"=1\'-0"', Fraction(1, 96)),
    ('3/16"=1\'-0"', Fraction(1, 64)),
    ('1/4"=1\'-0"', Fraction(1, 48)),
    ('3/8"=1\'-0"', Fraction(1, 32)),
    ('1/2"=1\'-0"', Fraction(1, 24)),
    ('3/4"=1\'-0"', Fraction(1, 16)),
    ('1"=1\'-0"', Fraction(1, 12)),
    ('1-1/2"=1\'-0"', Fraction(1, 8)),
    ("1:50", Fraction(1, 50)),
    ("1:100", Fraction(1, 100)),
    ("1:200", Fraction(1, 200)),
)


def parse_dimension_exact_q(raw_text: str) -> dict[str, Any] | None:
    """Parse an imperial or metric dimension string into exact rational inches (`Fraction`).

    Supported forms:
      - Imperial feet-inches: `28'-0"`, `12'-6 1/2"`, `9'-3-1/4"`, `4'-5"`
      - Pure feet: `12'`
      - Pure inches / fractional inches: `36"`, `8 1/2"`, `7-3/4"`, `3/4"`
      - Metric explicit units: `3500 mm`, `2.45 m`, `120 cm` (exact 25.4 mm/in conversion)
    """
    s = raw_text.strip()
    if not s:
        return None
    s = (
        s.replace("\u2019", "'")
        .replace("\u2018", "'")
        .replace("\u201d", '"')
        .replace("\u201c", '"')
        .replace("\u2013", "-")
        .replace("\u2014", "-")
    )
    s = re.sub(r"\s+", " ", s)

    # 1. Feet + inches + optional fraction
    m = re.fullmatch(
        r"(\d{1,3})\s*'\s*[-\s]?\s*(\d{1,2})(?:[\s-]+(\d{1,2})/(\d{1,2}))?\s*\"?",
        s,
    )
    if m:
        ft = int(m.group(1))
        inch = int(m.group(2))
        if inch >= 12 or ft > 400:
            return None
        frac = Fraction(0, 1)
        if m.group(3) is not None and m.group(4) is not None:
            num, den = int(m.group(3)), int(m.group(4))
            if den not in (2, 4, 8, 16, 32) or num <= 0 or num >= den:
                return None
            frac = Fraction(num, den)
        total_in = Fraction(ft * 12 + inch, 1) + frac
        if total_in <= 0:
            return None
        canon = f"{ft}'-{inch}" + (f" {frac.numerator}/{frac.denominator}" if frac else "") + '"'
        return {"inches": total_in, "canonical": canon, "kind": "imperial_ft_in"}

    # 2. Pure feet
    m = re.fullmatch(r"(\d{1,3})\s*'", s)
    if m:
        ft = int(m.group(1))
        if 1 <= ft <= 400:
            return {"inches": Fraction(ft * 12, 1), "canonical": f"{ft}'-0\"", "kind": "imperial_ft"}

    # 3. Pure inches with optional fraction
    m = re.fullmatch(r"(\d{1,3})(?:[\s-]+(\d{1,2})/(\d{1,2}))?\s*\"", s)
    if m:
        inch = int(m.group(1))
        if inch > 600:
            return None
        frac = Fraction(0, 1)
        if m.group(2) is not None and m.group(3) is not None:
            num, den = int(m.group(2)), int(m.group(3))
            if den not in (2, 4, 8, 16, 32) or num <= 0 or num >= den:
                return None
            frac = Fraction(num, den)
        total_in = Fraction(inch, 1) + frac
        if total_in <= 0:
            return None
        canon = f"{inch}" + (f" {frac.numerator}/{frac.denominator}" if frac else "") + '"'
        return {"inches": total_in, "canonical": canon, "kind": "imperial_in"}

    # 4. Pure fractional inches
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})\s*\"", s)
    if m:
        num, den = int(m.group(1)), int(m.group(2))
        if den in (2, 4, 8, 16, 32) and 0 < num < den:
            return {"inches": Fraction(num, den), "canonical": f'{num}/{den}"', "kind": "imperial_frac_in"}

    # 5. Metric lengths with explicit unit suffix (exact international inch = 25.4 mm = 127/5 mm)
    m = re.fullmatch(r"(\d{1,6}(?:\.\d{1,4})?)\s*(mm|cm|m)", s, flags=re.IGNORECASE)
    if m:
        val_q = Fraction(m.group(1))
        unit = m.group(2).lower()
        if val_q <= 0:
            return None
        if unit == "mm":
            mm_q = val_q
        elif unit == "cm":
            mm_q = val_q * Fraction(10, 1)
        else:
            mm_q = val_q * Fraction(1000, 1)
        inches_q = mm_q * Fraction(5, 127)
        if inches_q > Fraction(4800, 1):
            return None
        return {"inches": inches_q, "canonical": f"{m.group(1)} {unit}", "kind": f"metric_{unit}"}

    return None


def parse_scale_exact_q(raw_text: str) -> dict[str, Any] | None:
    """Parse an architectural or metric scale string into exact rational `paper / real`."""
    if not raw_text:
        return None
    s = (
        raw_text.replace("\u2019", "'")
        .replace("\u2018", "'")
        .replace("\u201d", '"')
        .replace("\u201c", '"')
        .replace("\u2013", "-")
        .replace("\u2014", "-")
    )
    upper = s.upper()
    if re.search(r"\bN\.?\s*T\.?\s*S\.?\b|NOT\s+TO\s+SCALE", upper):
        return {"status": "NTS", "canonical": "NTS", "scale_q": None}

    for m in re.finditer(
        r"(?:(\d+)\s*[- ]\s*)?(\d{1,2})\s*/\s*(\d{1,2})\s*['\"]?\s*=\s*1\s*['\"]?\s*[-]?\s*0\s*['\"]?",
        s,
    ):
        whole = int(m.group(1)) if m.group(1) else 0
        num = int(m.group(2))
        den = int(m.group(3))
        hit = EXACT_UNREDUCED_SCALES.get((whole, num, den))
        if hit is not None:
            return {"status": "VALID_SCALE", "canonical": hit[0], "scale_q": hit[1]}

    m = re.search(r"\b(\d)\s*['\"]\s*=\s*1\s*['\"]?\s*[-]?\s*0\s*['\"]?", s)
    if m:
        paper_in = Fraction(int(m.group(1)), 1)
        ratio = paper_in / Fraction(12, 1)
        for canon, std_q in STANDARD_ARCH_SCALES_Q:
            if ratio == std_q:
                return {"status": "VALID_SCALE", "canonical": canon, "scale_q": std_q}

    m = re.search(r"\b1\s*:\s*(50|100|200)\b", s)
    if m:
        den = int(m.group(1))
        return {"status": "VALID_SCALE", "canonical": f"1:{den}", "scale_q": Fraction(1, den)}

    return None
