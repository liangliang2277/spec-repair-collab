"""Invoice creation and partial refund settlement."""

from __future__ import annotations

from .discounts import Coupon, apply_coupons
from .models import Invoice, LineItem, RefundRecord


class BillingLedger:
    def __init__(self) -> None:
        self.invoices: dict[str, Invoice] = {}
        self.refunds: dict[str, RefundRecord] = {}


def create_invoice(
    invoice_id: str,
    items: list[tuple[str, int, int]],
    coupons: list[Coupon] | None = None,
    tax_bps: int = 0,
) -> Invoice:
    line_items = [LineItem(sku=s, unit_price_cents=p, qty=q) for s, p, q in items]
    subtotal = sum(li.gross_cents for li in line_items)
    discount = apply_coupons(subtotal, coupons or [])
    net = subtotal - discount

    for li in line_items:
        li.net_cents = (li.gross_cents * net) // subtotal if subtotal else 0
        li.tax_cents = int(round(li.net_cents * tax_bps / 10000.0))

    total_tax = sum(li.tax_cents for li in line_items)
    return Invoice(
        invoice_id=invoice_id,
        items=line_items,
        subtotal_cents=subtotal,
        discount_cents=discount,
        net_cents=net,
        tax_cents=total_tax,
        total_cents=net + total_tax,
    )


def process_refund(
    ledger: BillingLedger,
    invoice_id: str,
    refund_id: str,
    sku: str,
    qty: int,
) -> RefundRecord:
    if refund_id in ledger.refunds:
        return ledger.refunds[refund_id]
    inv = ledger.invoices[invoice_id]
    item = next((li for li in inv.items if li.sku == sku), None)
    if item is None:
        raise ValueError(f"Unknown SKU: {sku}")
    if qty <= 0 or item.refunded_qty + qty > item.qty:
        raise ValueError("Invalid refund quantity")

    ref_net = (item.net_cents * qty) // item.qty
    ref_tax = (item.tax_cents * qty) // item.qty
    item.refunded_qty += qty
    item.refunded_net_cents += ref_net
    item.refunded_tax_cents += ref_tax

    rec = RefundRecord(
        refund_id=refund_id,
        invoice_id=invoice_id,
        sku=sku,
        qty=qty,
        net_cents=ref_net,
        tax_cents=ref_tax,
    )
    inv.refunds.append(rec)
    ledger.refunds[refund_id] = rec
    return rec
