"""Exponential backoff schedule calculation."""

from __future__ import annotations


def compute_backoff_delays(
    max_retries: int,
    base_delay: float = 0.1,
    max_delay: float = 1.0,
) -> list[float]:
    return [base_delay * (2 ** i) for i in range(1, max_retries + 1)]
