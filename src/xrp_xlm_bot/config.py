from __future__ import annotations

import os
import math
from dataclasses import dataclass
from typing import Literal

Mode = Literal["paper", "demo", "live"]
LIVE_CONFIRMATION = "I_UNDERSTAND_LIVE_TRADING_RISKS"
LIVE_CLAUDE_CONFIRMATION = "I_ACCEPT_CLAUDE_DRIVEN_LIVE_TRADING_RISKS"
OKX_TIMEFRAMES = frozenset(
    {"1m", "3m", "5m", "15m", "30m", "1h", "2h", "4h", "6h", "12h", "1d", "1w", "1M", "3M"}
)


def _positive_float(name: str, default: float) -> float:
    try:
        value = float(os.getenv(name, str(default)))
    except ValueError as exc:
        raise ValueError(f"{name} must be a finite number greater than zero") from exc
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be a finite number greater than zero")
    return value


def _positive_int(name: str, default: int) -> int:
    value = int(os.getenv(name, str(default)))
    if value <= 0:
        raise ValueError(f"{name} must be greater than zero")
    return value


@dataclass(frozen=True)
class Settings:
    mode: Mode
    api_key: str
    secret: str
    password: str
    symbols: tuple[str, ...]
    timeframe: str
    fast_period: int
    slow_period: int
    poll_seconds: float
    max_order_usdt: float
    max_total_exposure_usdt: float
    starting_budget_usdt: float
    paper_start_usdt: float
    claude_agent_enabled: bool
    anthropic_api_key: str
    anthropic_model: str
    claude_max_calls_per_day: int

    @classmethod
    def from_env(cls) -> "Settings":
        mode = os.getenv("BOT_MODE", "paper").strip().lower()
        if mode not in {"paper", "demo", "live"}:
            raise ValueError("BOT_MODE must be one of: paper, demo, live")

        symbols = tuple(
            item.strip().upper()
            for item in os.getenv("BOT_SYMBOLS", "XRP/USDT,XLM/USDT").split(",")
            if item.strip()
        )
        if not symbols or any(symbol not in {"XRP/USDT", "XLM/USDT"} for symbol in symbols):
            raise ValueError("BOT_SYMBOLS may contain only XRP/USDT and XLM/USDT")
        if len(set(symbols)) != len(symbols):
            raise ValueError("BOT_SYMBOLS cannot contain duplicate markets")

        fast = _positive_int("BOT_FAST_PERIOD", 9)
        slow = _positive_int("BOT_SLOW_PERIOD", 21)
        if fast >= slow:
            raise ValueError("BOT_FAST_PERIOD must be less than BOT_SLOW_PERIOD")
        timeframe = os.getenv("BOT_TIMEFRAME", "5m")
        if timeframe not in OKX_TIMEFRAMES:
            raise ValueError(
                "BOT_TIMEFRAME must be supported by OKX: " + ", ".join(sorted(OKX_TIMEFRAMES))
            )

        settings = cls(
            mode=mode,  # type: ignore[arg-type]
            api_key=os.getenv("OKX_API_KEY", ""),
            secret=os.getenv("OKX_SECRET", ""),
            password=os.getenv("OKX_PASSWORD", ""),
            symbols=symbols,
            timeframe=timeframe,
            fast_period=fast,
            slow_period=slow,
            poll_seconds=_positive_float("BOT_POLL_SECONDS", 30),
            max_order_usdt=_positive_float("BOT_MAX_ORDER_USDT", 10),
            max_total_exposure_usdt=_positive_float("BOT_MAX_TOTAL_EXPOSURE_USDT", 100),
            starting_budget_usdt=_positive_float("BOT_STARTING_BUDGET_USDT", 100),
            paper_start_usdt=_positive_float("BOT_PAPER_START_USDT", 100),
            claude_agent_enabled=os.getenv("ZEUS_CLAUDE_AGENT_ENABLED", "false").strip().lower()
            in {"true", "1", "yes"},
            anthropic_api_key=os.getenv("ANTHROPIC_API_KEY", ""),
            anthropic_model=os.getenv("ANTHROPIC_MODEL", "").strip(),
            claude_max_calls_per_day=_positive_int("ZEUS_MAX_CLAUDE_CALLS_PER_DAY", 4),
        )
        if settings.mode in {"demo", "live"} and not all((settings.api_key, settings.secret, settings.password)):
            raise ValueError("Demo/live mode requires OKX_API_KEY, OKX_SECRET, and OKX_PASSWORD")
        if settings.max_total_exposure_usdt > settings.starting_budget_usdt:
            raise ValueError("BOT_MAX_TOTAL_EXPOSURE_USDT cannot exceed BOT_STARTING_BUDGET_USDT")
        if abs(settings.paper_start_usdt - settings.starting_budget_usdt) > 0.01:
            raise ValueError("BOT_PAPER_START_USDT must match BOT_STARTING_BUDGET_USDT")
        agent_toggle = os.getenv("ZEUS_CLAUDE_AGENT_ENABLED", "false").strip().lower()
        if agent_toggle not in {"true", "false", "1", "0", "yes", "no"}:
            raise ValueError("ZEUS_CLAUDE_AGENT_ENABLED must be true or false")
        if settings.claude_agent_enabled and not settings.anthropic_api_key:
            raise ValueError("Claude agent enabled but ANTHROPIC_API_KEY is missing")
        if settings.claude_agent_enabled and not settings.anthropic_model:
            raise ValueError("Claude agent enabled but ANTHROPIC_MODEL is missing")
        if settings.mode == "live" and os.getenv("LIVE_TRADING_CONFIRM") != LIVE_CONFIRMATION:
            raise ValueError(
                "Live mode blocked: set LIVE_TRADING_CONFIRM=" + LIVE_CONFIRMATION
            )
        if (
            settings.mode == "live"
            and settings.claude_agent_enabled
            and os.getenv("ZEUS_CLAUDE_LIVE_CONFIRM") != LIVE_CLAUDE_CONFIRMATION
        ):
            raise ValueError(
                "Claude-driven live mode blocked: set ZEUS_CLAUDE_LIVE_CONFIRM="
                + LIVE_CLAUDE_CONFIRMATION
            )
        return settings
