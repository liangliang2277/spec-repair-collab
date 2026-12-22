# Limit Order Book Engine Specification

1. **Order Validation (`orderbook/models.py` & `orderbook/book.py`)**:
   - `side` must be `"BUY"` or `"SELL"`, `price_ticks > 0` (int), `qty > 0` (int), `time_in_force` in `{"GTC", "IOC", "FOK"}`; duplicate `order_id` raises `ValueError`.
2. **Price-Time Priority & Maker Pricing (`orderbook/book.py`)**:
   - Resting bids match highest `price_ticks` first, ties broken by earliest arrival sequence (FIFO).
   - Resting asks match lowest `price_ticks` first, ties broken by earliest arrival sequence (FIFO).
   - Every trade executes at the **resting maker order's** `price_ticks` (`maker_order_id` = resting, `taker_order_id` = incoming).
3. **Self-Trade Prevention (`cancel_resting`)**:
   - When an incoming order would cross a resting order belonging to the **same `account_id`**, NO trade occurs between them; instead, the resting order is immediately **cancelled** (removed from the book), and matching continues against the next eligible resting order!
4. **Time-In-Force Semantics (`GTC`, `IOC`, `FOK`)**:
   - `GTC`: unfilled remainder rests on the book.
   - `IOC` (Immediate-Or-Cancel): executes whatever quantity can fill immediately; any unfilled remainder is cancelled (does NOT rest on the book).
   - `FOK` (Fill-Or-Kill): ALL-OR-NOTHING atomic execution! If the full `qty` cannot be filled immediately against eligible resting orders (excluding same-account resting orders, which MUST NOT be cancelled if the FOK order kills/aborts!), then ZERO trades occur and the book state remains 100% unchanged!
5. **Cancellation (`cancel_order`)**:
   - Returns `True` if an active resting order was removed, `False` if unknown/already filled/already cancelled.
