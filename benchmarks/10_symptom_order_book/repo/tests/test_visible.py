from orderbook import Order, OrderBook


def test_crossing_order_executes_at_maker_price():
    ob = OrderBook()
    ob.submit(Order("s1", "acct_a", "SELL", price_ticks=100, qty=5))
    trades = ob.submit(Order("b1", "acct_b", "BUY", price_ticks=105, qty=5))
    assert len(trades) == 1
    assert trades[0].price_ticks == 100
