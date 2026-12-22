from ledger import BillingLedger, Coupon, create_invoice, process_refund


def test_coupon_ordering_and_allocation_sum():
    inv = create_invoice(
        "inv-1",
        items=[("A", 100, 1), ("B", 100, 1), ("C", 100, 1)],
        coupons=[Coupon("FIX50", "fixed", 50), Coupon("P10", "percent", 1000)],
        tax_bps=825,
    )
    # 300 -> 10% off = 270 -> fixed 50 off = 220 net.
    assert inv.net_cents == 220
    assert sum(i.net_cents for i in inv.items) == 220


def test_multi_step_partial_refund_exact_cents():
    ledger = BillingLedger()
    inv = create_invoice("inv-2", items=[("X", 100, 3)], coupons=[Coupon("C1", "fixed", 100)], tax_bps=500)
    ledger.invoices[inv.invoice_id] = inv
    # net = 200 across 3 units; 3 single-unit refunds must sum to exact net & tax!
    r1 = process_refund(ledger, "inv-2", "r1", "X", 1)
    r2 = process_refund(ledger, "inv-2", "r2", "X", 1)
    r3 = process_refund(ledger, "inv-2", "r3", "X", 1)
    assert r1.net_cents + r2.net_cents + r3.net_cents == inv.net_cents
    assert r1.tax_cents + r2.tax_cents + r3.tax_cents == inv.tax_cents
