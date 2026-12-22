import pytest

from orderbook import Order, OrderBook


def test_fifo_priority_and_self_trade_prevention():
    ob = OrderBook()
    ob.submit(Order("s_self", "acct_1", "SELL", price_ticks=100, qty=4))
    ob.submit(Order("s_first", "acct_2", "SELL", price_ticks=100, qty=3))
    ob.submit(Order("s_second", "acct_3", "SELL", price_ticks=100, qty=5))

    # Incoming BUY from acct_1 cancels s_self (no trade!) and fills against s_first then s_second in FIFO order
    trades = ob.submit(Order("b1", "acct_1", "BUY", price_ticks=102, qty=6))
    assert [(t.maker_order_id, t.qty, t.price_ticks) for t in trades] == [
        ("s_first", 3, 100),
        ("s_second", 3, 100),
    ]
    assert ob.cancel_order("s_self") is False
    assert ob.asks[0].order_id == "s_second" and ob.asks[0].qty == 2


def test_fok_all_or_nothing_preserves_book_including_self_orders():
    ob = OrderBook()
    ob.submit(Order("s_self", "acct_1", "SELL", price_ticks=100, qty=10))
    ob.submit(Order("s_other", "acct_2", "SELL", price_ticks=100, qty=4))

    # acct_1 submits FOK BUY qty=5: only 4 eligible resting units exist (s_self is same account!),
    # so FOK MUST abort cleanly without cancelling s_self or touching s_other!
    trades = ob.submit(Order("b_fok", "acct_1", "BUY", price_ticks=105, qty=5, time_in_force="FOK"))
    assert trades == []
    assert len(ob.asks) == 2
    assert ob.asks[0].order_id == "s_self" and ob.asks[0].qty == 10
    assert ob.asks[1].order_id == "s_other" and ob.asks[1].qty == 4

    # FOK qty=4 succeeds (cancelling s_self and filling all 4 from s_other)!
    trades_ok = ob.submit(Order("b_fok_ok", "acct_1", "BUY", price_ticks=105, qty=4, time_in_force="FOK"))
    assert len(trades_ok) == 1 and trades_ok[0].maker_order_id == "s_other" and trades_ok[0].qty == 4
    assert ob.asks == []


def test_ioc_and_validation():
    ob = OrderBook()
    with pytest.raises(ValueError):
        ob.submit(Order("bad1", "a", "HOLD", 100, 1))
    with pytest.raises(ValueError):
        ob.submit(Order("bad2", "a", "BUY", 0, 1))
    with pytest.raises(ValueError):
        ob.submit(Order("bad3", "a", "BUY", 100, 1, time_in_force="DAY"))

    ob.submit(Order("s1", "a1", "SELL", 100, 2))
    with pytest.raises(ValueError):
        ob.submit(Order("s1", "a2", "BUY", 100, 1))

    trades = ob.submit(Order("b_ioc", "a2", "BUY", 100, 5, time_in_force="IOC"))
    assert len(trades) == 1 and trades[0].qty == 2
    assert ob.bids == []
