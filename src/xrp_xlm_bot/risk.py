from __future__ import annotations


def allowed_buy_quote(
    requested_usdt: float,
    available_usdt: float,
    current_exposure_usdt: float,
    max_order_usdt: float,
    max_total_exposure_usdt: float,
) -> float:
    """Return a capped buy size in USDT, or zero when limits/balance block it."""
    values = (
        requested_usdt,
        available_usdt,
        current_exposure_usdt,
        max_order_usdt,
        max_total_exposure_usdt,
    )
    if any(value < 0 for value in values):
        raise ValueError("Risk inputs cannot be negative")
    remaining_exposure = max(0.0, max_total_exposure_usdt - current_exposure_usdt)
    return min(requested_usdt, available_usdt, max_order_usdt, remaining_exposure)
