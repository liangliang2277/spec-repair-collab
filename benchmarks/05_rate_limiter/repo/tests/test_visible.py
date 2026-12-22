import pytest

from limiter import TokenBucketLimiter


class FakeClock:
    def __init__(self, now: float = 0.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def test_refill_capped_at_capacity():
    clk = FakeClock(0.0)
    lim = TokenBucketLimiter(capacity=5.0, refill_rate=2.0, clock=clk)
    clk.now = 100.0
    assert lim.allow(5.0) is True
    assert lim.allow(1.0) is False


def test_backward_clock_jump_does_not_lose_tokens():
    clk = FakeClock(10.0)
    lim = TokenBucketLimiter(capacity=5.0, refill_rate=1.0, clock=clk)
    clk.now = 5.0
    assert lim.allow(5.0) is True


def test_time_until_allowed_zero_when_ready():
    clk = FakeClock(0.0)
    lim = TokenBucketLimiter(capacity=4.0, refill_rate=2.0, clock=clk)
    assert lim.time_until_allowed(2.0) == pytest.approx(0.0)
