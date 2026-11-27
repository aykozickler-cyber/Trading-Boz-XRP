from __future__ import annotations

from typing import Literal, Sequence

Signal = Literal["buy", "sell", "hold"]


def _sma(values: Sequence[float], period: int) -> float:
    return sum(values[-period:]) / period


def crossover_signal(closes: Sequence[float], fast_period: int, slow_period: int) -> Signal:
    """Return a signal only when the latest completed candles cross the averages."""
    if fast_period <= 0 or slow_period <= fast_period:
        raise ValueError("Periods must satisfy 0 < fast_period < slow_period")
    if len(closes) < slow_period + 1:
        return "hold"

    previous_fast = _sma(closes[:-1], fast_period)
    previous_slow = _sma(closes[:-1], slow_period)
    current_fast = _sma(closes, fast_period)
    current_slow = _sma(closes, slow_period)

    if previous_fast <= previous_slow and current_fast > current_slow:
        return "buy"
    if previous_fast >= previous_slow and current_fast < current_slow:
        return "sell"
    return "hold"
