import pytest

from cache import LRUTTLCache


class FakeClock:
    def __init__(self, now: float = 0.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def test_validation_errors():
    with pytest.raises(ValueError):
        LRUTTLCache(capacity=0)
    with pytest.raises(ValueError):
        LRUTTLCache(capacity=2, default_ttl=0)
    c = LRUTTLCache(capacity=2, default_ttl=10.0)
    with pytest.raises(ValueError):
        c.put("k", 1, ttl=-1.0)


def test_exact_boundary_expiration_and_len():
    clk = FakeClock(100.0)
    c = LRUTTLCache(capacity=3, default_ttl=10.0, clock=clk)
    c.put("a", 1, ttl=5.0)
    c.put("b", 2, ttl=10.0)
    clk.now = 105.0
    assert len(c) == 1
    assert c.get("a") is None
    assert c.misses == 1
    assert c.get("b") == 2
    assert c.hits == 1


def test_update_existing_key_refreshes_ttl():
    clk = FakeClock(0.0)
    c = LRUTTLCache(capacity=2, default_ttl=10.0, clock=clk)
    c.put("a", 1, ttl=5.0)
    clk.now = 4.0
    c.put("a", 2, ttl=10.0)
    clk.now = 10.0
    assert c.get("a") == 2
