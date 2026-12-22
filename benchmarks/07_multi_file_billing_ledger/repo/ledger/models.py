"""Domain models for billing and refunds."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class LineItem:
    sku: str
    unit_price_cents: int
    qty: int
    net_cents: int = 0
    tax_cents: int = 0
    refunded_qty: int = 0
    refunded_net_cents: int = 0
    refunded_tax_cents: int = 0

    @property
    def gross_cents(self) -> int:
        return self.unit_price_cents * self.qty


@dataclass
class RefundRecord:
    refund_id: str
    invoice_id: str
    sku: str
    qty: int
    net_cents: int
    tax_cents: int

    @property
    def total_cents(self) -> int:
        return self.net_cents + self.tax_cents


@dataclass
class Invoice:
    invoice_id: str
    items: list[LineItem]
    subtotal_cents: int
    discount_cents: int
    net_cents: int
    tax_cents: int
    total_cents: int
    refunds: list[RefundRecord] = field(default_factory=list)
