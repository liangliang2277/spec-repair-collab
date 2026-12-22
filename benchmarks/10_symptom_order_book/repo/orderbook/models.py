"""Order and Trade models."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Order:
    order_id: str
    account_id: str
    side: str  # "BUY" or "SELL"
    price_ticks: int
    qty: int
    time_in_force: str = "GTC"
    seq: int = 0


@dataclass(frozen=True)
class Trade:
    maker_order_id: str
    taker_order_id: str
    price_ticks: int
    qty: int
