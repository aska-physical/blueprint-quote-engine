"""Positive architectural lengths in inches, scale as model/paper ratio."""

import re
from fractions import Fraction as Q

_NUM = r"(?:\d{1,7}(?:\.\d{1,5})?|\d{1,7} \d{1,5}/\d{1,5}|\d{1,5}/\d{1,5})"
_IMPERIAL = re.compile(
    rf"(?:(\d{{1,7}})\s*(?:'|FT)(?:\s*-?\s*({_NUM})\s*(?:\"|IN))?|({_NUM})\s*(?:\"|IN))",
    re.ASCII,
)
_METRIC = re.compile(rf"({_NUM})\s*(MM|CM|M)", re.ASCII)
_RATIO = re.compile(r"(\d{1,6})\s*:\s*(\d{1,6})", re.ASCII)


def _clean(s):
    s = s.strip().upper().replace("′", "'").replace("″", '"').replace("−", "-")
    if not s.isascii() or len(s) > 100:
        raise ValueError("invalid architectural notation")
    return " ".join(s.split())


def _quantity(s):
    if "/" not in s:
        return Q(s)
    whole, _, part = s.rpartition(" ")
    a, b = map(int, part.split("/"))
    if not 0 < a < b:
        raise ValueError("invalid fractional part")
    return int(whole or 0) + Q(a, b)


def parse_dimension(text):
    s = _clean(text)
    if m := _IMPERIAL.fullmatch(s):
        ft, part, inches = m.groups()
        tail = _quantity(part or inches or "0")
        if ft and tail >= 12:
            raise ValueError("invalid inches after feet")
        result = 12 * int(ft or 0) + tail
    elif m := _METRIC.fullmatch(s):
        result = _quantity(m[1]) * {"MM": 5, "CM": 50, "M": 5000}[m[2]] / 127
    else:
        raise ValueError("unrecognized dimension")
    if result <= 0:
        raise ValueError("nonpositive dimension")
    return result


def parse_scale(text):
    s = re.sub(r"^SCALE\s*:?\s*", "", _clean(text))
    if m := _RATIO.fullmatch(s):
        a, b = map(int, m.groups())
        if a and b:
            return Q(b, a)
    if s.count("=") == 1:
        paper, model = s.split("=")
        return parse_dimension(model) / parse_dimension(paper)
    raise ValueError("unrecognized scale")
