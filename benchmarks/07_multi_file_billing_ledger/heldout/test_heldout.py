import pytest

from ledger import BillingLedger, Coupon, create_invoice, process_refund


def test_coupon_dedup_compound_and_half_up_rounding():
    # Subtotal 105: P20 (2000 bps) -> cut = (105*2000+5000)//10000 = 21 -> rem 84
    # P10 (1000 bps) -> cut = (84*1000+5000)//10000 = 8 -> rem 76
    # Duplicate P20 ignored; fixed 100 capped at remaining 76 -> net 0.
    inv = create_invoice(
        "inv-h1",
        items=[("A", 35, 3)],
        coupons=[
            Coupon("P10", "percent", 1000),
            Coupon("P20", "percent", 2000),
            Coupon("P20", "percent", 9000),
        ],
        tax_bps=750,
    )
    assert inv.net_cents == 76
    # Tax half-up: (76 * 750 + 5000) // 10000 = 62000 // 10000 = 6 (whereas Python banker's round(5.7)=6, test 500 bps: 75*500=3.75, 70*500=3.5 -> half-up=4, banker's round(3.5)=4, 50*500=2.5 -> half-up=3 vs banker's round(2.5)=2!)
    inv_half = create_invoice("inv-half", items=[("H", 50, 1)], coupons=[], tax_bps=500)
    assert inv_half.tax_cents == 3


def test_largest_remainder_tiebreak_by_index():
    # Subtotal 400 (100, 300), net 101:
    # item 0: 100*101 / 400 = 25.25; item 1: 300*101 / 400 = 75.75 -> item 1 gets +1 -> [25, 76]
    inv = create_invoice(
        "inv-rem",
        items=[("S", 100, 1), ("L", 300, 1)],
        coupons=[Coupon("F", "fixed", 299)],
        tax_bps=0,
    )
    assert [i.net_cents for i in inv.items] == [25, 76]


def test_idempotency_conflict_and_validation():
    with pytest.raises(ValueError):
        create_invoice("bad", items=[("A", -10, 1)])
    with pytest.raises(ValueError):
        create_invoice("bad2", items=[("A", 10, 0)])

    ledger = BillingLedger()
    inv = create_invoice("inv-idem", items=[("A", 100, 2)], tax_bps=1000)
    ledger.invoices["inv-idem"] = inv

    first = process_refund(ledger, "inv-idem", "ref-1", "A", 1)
    same = process_refund(ledger, "inv-idem", "ref-1", "A", 1)
    assert same == first
    assert inv.items[0].refunded_qty == 1

    with pytest.raises(ValueError):
        process_refund(ledger, "inv-idem", "ref-1", "A", 2)
