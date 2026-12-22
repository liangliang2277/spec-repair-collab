"""Coupon normalization and discount calculation."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Coupon:
    code: str
    kind: str  # "percent" (basis points 0..10000) or "fixed" (cents)
    value: int


def apply_coupons(subtotal_cents: int, coupons: list[Coupon]) -> int:
    if subtotal_cents <= 0 or not coupons:
        return 0
    remaining = subtotal_cents
    for c in coupons:
        if c.kind == "percent":
            cut = int(round(remaining * (c.value / 10000.0)))
            remaining -= cut
        elif c.kind == "fixed":
            remaining -= c.value
        else:
            raise ValueError(f"Unknown coupon kind: {c.kind}")
    return subtotal_cents - max(0, remaining)
