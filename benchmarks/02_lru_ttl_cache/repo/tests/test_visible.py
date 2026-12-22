from cache import LRUTTLCache


class FakeClock:
    def __init__(self, now: float = 0.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def test_expired_entry_does_not_evict_live_entry():
    clk = FakeClock(0.0)
    c = LRUTTLCache(capacity=2, default_ttl=10.0, clock=clk)
    c.put("a", 1, ttl=5.0)
    c.put("b", 2, ttl=20.0)
    clk.now = 5.0  # "a" is expired at now == expires_at
    c.put("c", 3, ttl=20.0)
    assert c.get("b") == 2
    assert c.get("c") == 3
    assert c.evictions == 0


def test_put_existing_refreshes_recency():
    clk = FakeClock(0.0)
    c = LRUTTLCache(capacity=2, default_ttl=10.0, clock=clk)
    c.put("a", 1)
    c.put("b", 2)
    c.put("a", 10)  # "a" becomes MRU; "b" is now LRU
    c.put("c", 3)
    assert c.get("a") == 10
    assert c.get("b") is None
    assert c.evictions == 1
