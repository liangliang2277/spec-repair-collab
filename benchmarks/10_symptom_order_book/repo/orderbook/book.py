"""In-memory price-time priority limit order book. See SPEC.md."""

from __future__ import annotations

from .models import Order, Trade


class OrderBook:
    def __init__(self) -> None:
        self.bids: list[Order] = []
        self.asks: list[Order] = []
        self._seen_ids: set[str] = set()
        self._seq = 0

    def submit(self, order: Order) -> list[Trade]:
        self._seq += 1
        order.seq = self._seq
        self._seen_ids.add(order.order_id)
        trades: list[Trade] = []

        if order.side == "BUY":
            self.asks.sort(key=lambda o: o.price_ticks)
            while order.qty > 0 and self.asks and self.asks[0].price_ticks <= order.price_ticks:
                maker = self.asks[0]
                fill = min(order.qty, maker.qty)
                trades.append(
                    Trade(
                        maker_order_id=maker.order_id,
                        taker_order_id=order.order_id,
                        price_ticks=order.price_ticks,
                        qty=fill,
                    )
                )
                order.qty -= fill
                maker.qty -= fill
                if maker.qty == 0:
                    self.asks.pop(0)
            if order.qty > 0 and order.time_in_force == "GTC":
                self.bids.append(order)
        else:
            self.bids.sort(key=lambda o: -o.price_ticks)
            while order.qty > 0 and self.bids and self.bids[0].price_ticks >= order.price_ticks:
                maker = self.bids[0]
                fill = min(order.qty, maker.qty)
                trades.append(
                    Trade(
                        maker_order_id=maker.order_id,
                        taker_order_id=order.order_id,
                        price_ticks=order.price_ticks,
                        qty=fill,
                    )
                )
                order.qty -= fill
                maker.qty -= fill
                if maker.qty == 0:
                    self.bids.pop(0)
            if order.qty > 0 and order.time_in_force == "GTC":
                self.asks.append(order)

        return trades

    def cancel_order(self, order_id: str) -> bool:
        for book in (self.bids, self.asks):
            for idx, o in enumerate(book):
                if o.order_id == order_id:
                    book.pop(idx)
                    return True
        return False
