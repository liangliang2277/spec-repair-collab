import pytest

from limiter import TokenBucketLimiter


class FakeClock:
    def __init__(self, now: float = 0.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def test_validation_and_over_capacity():
    with pytest.raises(ValueError):
        TokenBucketLimiter(capacity=0, refill_rate=1.0)
    with pytest.raises(ValueError):
        TokenBucketLimiter(capacity=5, refill_rate=-1.0)
    clk = FakeClock(0.0)
    lim = TokenBucketLimiter(capacity=3.0, refill_rate=1.0, clock=clk)
    with pytest.raises(ValueError):
        lim.allow(0.0)
    assert lim.allow(4.0) is False
    with pytest.raises(ValueError):
        lim.time_until_allowed(4.0)


def test_backward_clock_does_not_rewind_last_refill():
    clk = FakeClock(10.0)
    lim = TokenBucketLimiter(capacity=5.0, refill_rate=1.0, clock=clk)
    assert lim.allow(5.0) is True
    clk.now = 2.0  # backward jump
    assert lim.allow(1.0) is False
    clk.now = 10.0  # returns to original time -> still 0 elapsed since last_refill=10.0
    assert lim.allow(1.0) is False
    assert lim.time_until_allowed(2.0) == pytest.approx(2.0)
