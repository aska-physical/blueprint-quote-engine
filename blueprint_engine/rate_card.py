"""Strict exact-arithmetic rate-card loader and validator (JSON and CSV).

Rate cards hold proprietary pricing and live strictly outside git (for example, in a local
mounted folder or pointed to by `BLUEPRINT_RATE_CARD_PATH`). All monetary amounts are parsed
into integer minor units (cents) and all factors/rates into exact `fractions.Fraction`.
"""
from __future__ import annotations

import csv
import json
import os
import re
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

ALLOWED_UNITS = frozenset({"m", "m2", "m3", "ft", "lf", "sqft", "cuft", "cy", "ea", "kg", "lb", "t"})
ALLOWED_ROUNDING = frozenset({"half_up_cent", "ceil_cent", "ceil_dollar"})
_DECIMAL_RE = re.compile(r"^\d+(?:\.\d{1,6})?$")
_MONEY_RE = re.compile(r"^\d+(?:\.\d{1,2})?$")


@dataclass(frozen=True)
class RateItem:
    code: str
    description: str
    unit: str
    material_cents: int
    labour_cents: int
    equipment_cents: int
    waste_factor: Fraction  # e.g., Fraction(5, 100) for 5% waste
    min_billable_qty: Fraction

    @property
    def unit_rate_cents(self) -> int:
        return self.material_cents + self.labour_cents + self.equipment_cents


@dataclass(frozen=True)
class RateCard:
    schema_version: str
    source: str
    currency: str
    tax_rate: Fraction
    overhead_rate: Fraction
    profit_rate: Fraction
    mobilization_cents: int
    rounding: str
    items: dict[str, RateItem]


def _parse_nonneg_cents(raw: Any, field: str) -> int:
    if isinstance(raw, bool):
        raise ValueError(f"{field}: boolean not allowed")
    if isinstance(raw, int):
        if raw < 0:
            raise ValueError(f"{field}: negative cents ({raw})")
        return raw
    if isinstance(raw, str):
        s = raw.strip()
        if not _MONEY_RE.fullmatch(s):
            raise ValueError(f"{field}: expected non-negative dollar string with <=2 decimals, got {raw!r}")
        q = Fraction(s) * 100
        if q.denominator != 1:
            raise ValueError(f"{field}: non-integer cents")
        return int(q.numerator)
    raise ValueError(f"{field}: expected integer cents or decimal string, got {type(raw).__name__}")


def _parse_nonneg_fraction(raw: Any, field: str, max_val: Fraction | None = None) -> Fraction:
    if isinstance(raw, bool):
        raise ValueError(f"{field}: boolean not allowed")
    if isinstance(raw, int):
        q = Fraction(raw, 1)
    elif isinstance(raw, str):
        s = raw.strip()
        if "/" in s:
            parts = s.split("/")
            if len(parts) != 2 or not parts[0].strip().isdigit() or not parts[1].strip().isdigit():
                raise ValueError(f"{field}: invalid rational string {raw!r}")
            den = int(parts[1].strip())
            if den <= 0:
                raise ValueError(f"{field}: non-positive denominator")
            q = Fraction(int(parts[0].strip()), den)
        elif _DECIMAL_RE.fullmatch(s):
            q = Fraction(s)
        else:
            raise ValueError(f"{field}: invalid numeric string {raw!r}")
    else:
        raise ValueError(f"{field}: floats are disallowed; pass int or string, got {type(raw).__name__}")
    if q < 0:
        raise ValueError(f"{field}: negative value {q}")
    if max_val is not None and q > max_val:
        raise ValueError(f"{field}: value {q} exceeds maximum {max_val}")
    return q


def _load_json_rate_card(path: Path) -> RateCard:
    def _reject_float(tok: str) -> Any:
        raise ValueError(f"float literal {tok!r} disallowed in exact rate card; quote as string or use integer cents")

    raw = json.loads(path.read_text(encoding="utf-8"), parse_float=_reject_float)
    if not isinstance(raw, dict):
        raise ValueError("rate card JSON root must be an object")

    schema_version = str(raw.get("schema_version", "")).strip()
    if schema_version != "1.0":
        raise ValueError(f"unsupported schema_version: {schema_version!r}")

    source = str(raw.get("source", "")).strip() or "LOCAL_PRIVATE_RATE_CARD"
    currency = str(raw.get("currency", "CAD")).strip().upper()
    if len(currency) != 3 or not currency.isalpha():
        raise ValueError(f"invalid ISO currency code: {currency!r}")

    rounding = str(raw.get("rounding", "half_up_cent")).strip()
    if rounding not in ALLOWED_ROUNDING:
        raise ValueError(f"unsupported rounding mode: {rounding!r}")

    tax_rate = _parse_nonneg_fraction(raw.get("tax_rate", "0"), "tax_rate", max_val=Fraction(1, 1))
    overhead_rate = _parse_nonneg_fraction(raw.get("overhead_rate", "0"), "overhead_rate", max_val=Fraction(2, 1))
    profit_rate = _parse_nonneg_fraction(raw.get("profit_rate", "0"), "profit_rate", max_val=Fraction(2, 1))
    mobilization_cents = _parse_nonneg_cents(raw.get("mobilization_cents", 0), "mobilization_cents")

    raw_items = raw.get("items")
    if not isinstance(raw_items, list) or not raw_items:
        raise ValueError("rate card must define a non-empty 'items' list")

    items: dict[str, RateItem] = {}
    for idx, entry in enumerate(raw_items):
        if not isinstance(entry, dict):
            raise ValueError(f"items[{idx}] must be an object")
        code = str(entry.get("code", "")).strip()
        if not code or not re.fullmatch(r"[A-Z0-9_.-]{2,64}", code):
            raise ValueError(f"items[{idx}].code invalid: {code!r}")
        if code in items:
            raise ValueError(f"duplicate item code: {code!r}")
        unit = str(entry.get("unit", "")).strip().lower()
        if unit not in ALLOWED_UNITS:
            raise ValueError(f"items[{idx}].unit invalid: {unit!r}")
        desc = str(entry.get("description", "")).strip()
        if not desc:
            raise ValueError(f"items[{idx}].description required")
        mat = _parse_nonneg_cents(entry.get("material_cents", 0), f"{code}.material_cents")
        lab = _parse_nonneg_cents(entry.get("labour_cents", 0), f"{code}.labour_cents")
        eqp = _parse_nonneg_cents(entry.get("equipment_cents", 0), f"{code}.equipment_cents")
        if mat + lab + eqp <= 0:
            raise ValueError(f"{code}: total unit rate must be positive")
        waste = _parse_nonneg_fraction(entry.get("waste_factor", "0"), f"{code}.waste_factor", max_val=Fraction(1, 1))
        min_qty = _parse_nonneg_fraction(entry.get("min_billable_qty", "0"), f"{code}.min_billable_qty")
        items[code] = RateItem(
            code=code,
            description=desc,
            unit=unit,
            material_cents=mat,
            labour_cents=lab,
            equipment_cents=eqp,
            waste_factor=waste,
            min_billable_qty=min_qty,
        )

    return RateCard(
        schema_version=schema_version,
        source=source,
        currency=currency,
        tax_rate=tax_rate,
        overhead_rate=overhead_rate,
        profit_rate=profit_rate,
        mobilization_cents=mobilization_cents,
        rounding=rounding,
        items=items,
    )


def _load_csv_rate_card(
    path: Path,
    currency: str = "CAD",
    tax_rate: str = "0.13",
    overhead_rate: str = "0",
    profit_rate: str = "0",
    mobilization_cents: int = 0,
    source: str = "LOCAL_PRIVATE_CSV_RATE_CARD",
) -> RateCard:
    required = {
        "code",
        "description",
        "unit",
        "material_dollars",
        "labour_dollars",
        "equipment_dollars",
        "waste_factor",
        "min_billable_qty",
    }
    items: dict[str, RateItem] = {}
    with path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames is None or not required.issubset(set(reader.fieldnames)):
            raise ValueError(f"CSV missing required columns: {sorted(required)}")
        for row_num, row in enumerate(reader, start=2):
            code = (row.get("code") or "").strip()
            if not code or code.startswith("#"):
                continue
            if not re.fullmatch(r"[A-Z0-9_.-]{2,64}", code):
                raise ValueError(f"row {row_num}: invalid code {code!r}")
            if code in items:
                raise ValueError(f"row {row_num}: duplicate code {code!r}")
            unit = (row.get("unit") or "").strip().lower()
            if unit not in ALLOWED_UNITS:
                raise ValueError(f"row {row_num}: invalid unit {unit!r}")
            desc = (row.get("description") or "").strip()
            if not desc:
                raise ValueError(f"row {row_num}: missing description")
            mat = _parse_nonneg_cents(row["material_dollars"], f"{code}.material_dollars")
            lab = _parse_nonneg_cents(row["labour_dollars"], f"{code}.labour_dollars")
            eqp = _parse_nonneg_cents(row["equipment_dollars"], f"{code}.equipment_dollars")
            if mat + lab + eqp <= 0:
                raise ValueError(f"row {row_num}: total unit rate must be positive")
            waste = _parse_nonneg_fraction(row.get("waste_factor") or "0", f"{code}.waste_factor", max_val=Fraction(1, 1))
            min_qty = _parse_nonneg_fraction(row.get("min_billable_qty") or "0", f"{code}.min_billable_qty")
            items[code] = RateItem(
                code=code,
                description=desc,
                unit=unit,
                material_cents=mat,
                labour_cents=lab,
                equipment_cents=eqp,
                waste_factor=waste,
                min_billable_qty=min_qty,
            )
    if not items:
        raise ValueError("CSV rate card contains zero active items")
    return RateCard(
        schema_version="1.0",
        source=source,
        currency=currency.upper(),
        tax_rate=_parse_nonneg_fraction(tax_rate, "tax_rate", max_val=Fraction(1, 1)),
        overhead_rate=_parse_nonneg_fraction(overhead_rate, "overhead_rate", max_val=Fraction(2, 1)),
        profit_rate=_parse_nonneg_fraction(profit_rate, "profit_rate", max_val=Fraction(2, 1)),
        mobilization_cents=_parse_nonneg_cents(mobilization_cents, "mobilization_cents"),
        rounding="half_up_cent",
        items=items,
    )


def load_rate_card(path: str | Path | None = None) -> RateCard:
    """Load and validate a JSON or CSV rate card from `path` or `BLUEPRINT_RATE_CARD_PATH`."""
    resolved_str = str(path) if path is not None else os.environ.get("BLUEPRINT_RATE_CARD_PATH", "").strip()
    if not resolved_str:
        raise ValueError("No rate card path supplied and BLUEPRINT_RATE_CARD_PATH is unset")
    resolved = Path(resolved_str)
    if not resolved.is_file():
        raise FileNotFoundError(f"Rate card file not found: {resolved}")
    suffix = resolved.suffix.lower()
    if suffix == ".json":
        return _load_json_rate_card(resolved)
    if suffix == ".csv":
        return _load_csv_rate_card(resolved)
    raise ValueError(f"Unsupported rate card format {suffix!r}; expected .json or .csv")
