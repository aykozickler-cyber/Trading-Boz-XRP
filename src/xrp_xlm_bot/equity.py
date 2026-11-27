from __future__ import annotations

import json
import math
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


class EquityGuard:
    """Persistent hard stop after the account reaches a target or loss floor."""

    def __init__(
        self,
        starting_budget_usdt: float,
        state_path: str | Path,
        target_equity_usdt: float = 1_000_000.0,
        stop_ratio: float = 0.5,
        duration_days: int = 90,
    ) -> None:
        if (
            not math.isfinite(starting_budget_usdt)
            or not math.isfinite(target_equity_usdt)
            or starting_budget_usdt <= 0
            or target_equity_usdt <= starting_budget_usdt
            or not 0 < stop_ratio < 1
            or duration_days <= 0
        ):
            raise ValueError("Invalid equity guard thresholds")
        self.starting_budget_usdt = starting_budget_usdt
        self.configured_target_equity = target_equity_usdt
        self.stop_ratio = stop_ratio
        self.duration_days = duration_days
        self.path = Path(state_path)
        self.initialized = self.path.exists()
        self.halted = False
        self.reason = ""
        self.starting_equity = starting_budget_usdt
        self.paper_wallet: dict[str, Any] | None = None
        self.started_at_utc: datetime | None = None
        self.agent_call_day_utc = ""
        self.agent_calls_today = 0

        if self.initialized:
            try:
                state: dict[str, Any] = json.loads(self.path.read_text(encoding="utf-8"))
                self.starting_equity = float(state["starting_equity_usdt"])
                self.halted = bool(state["halted"])
                self.reason = str(state.get("reason", ""))
                self.paper_wallet = state.get("paper_wallet")
                saved_target = float(state.get("target_equity_usdt", target_equity_usdt))
                self.started_at_utc = datetime.fromisoformat(state["started_at_utc"])
                saved_duration_days = int(state.get("duration_days", duration_days))
                self.agent_call_day_utc = str(state.get("agent_call_day_utc", ""))
                self.agent_calls_today = int(state.get("agent_calls_today", 0))
            except (OSError, ValueError, KeyError, TypeError) as exc:
                raise RuntimeError(
                    f"Cannot safely load trading stop state at {self.path}; inspect or repair it before trading"
                ) from exc
            if not math.isfinite(self.starting_equity) or self.starting_equity <= 0:
                raise RuntimeError("Saved starting equity is invalid; inspect the trading state before resuming")
            if not math.isfinite(saved_target) or abs(saved_target - target_equity_usdt) > 0.01:
                raise RuntimeError(
                    "Configured profit target differs from the saved trading state; "
                    "review the account and saved state before resuming"
                )
            if saved_duration_days != duration_days:
                raise RuntimeError("Configured trading duration differs from saved state; review it before resuming")
            if self.started_at_utc.tzinfo is None or self.agent_calls_today < 0:
                raise RuntimeError("Saved deadline or AI call budget is invalid; inspect state before resuming")
            if abs(self.starting_equity - starting_budget_usdt) > 0.01:
                raise RuntimeError(
                    "Configured starting budget differs from the saved trading state; "
                    "do not reset state unless you intentionally want to start a new trading run"
                )

    @property
    def target_equity(self) -> float:
        return self.configured_target_equity

    @property
    def stop_equity(self) -> float:
        return self.starting_equity * self.stop_ratio

    @property
    def deadline_utc(self) -> datetime | None:
        if self.started_at_utc is None:
            return None
        return self.started_at_utc + timedelta(days=self.duration_days)

    def initialize(self, equity_usdt: float, now: datetime | None = None) -> None:
        if self.initialized:
            return
        if not math.isfinite(equity_usdt) or equity_usdt <= 0:
            raise ValueError("Initial account equity must be a finite positive amount")
        if abs(equity_usdt - self.starting_budget_usdt) > max(1.0, self.starting_budget_usdt * 0.01):
            raise ValueError(
                f"First-run equity must be approximately {self.starting_budget_usdt:.2f} USDT; "
                f"found {equity_usdt:.2f} USDT"
            )
        self.starting_equity = equity_usdt
        self.started_at_utc = now or datetime.now(timezone.utc)
        if self.started_at_utc.tzinfo is None:
            raise ValueError("Start time must include a timezone")
        self.initialized = True
        self._save()

    def check(self, equity_usdt: float, now: datetime | None = None) -> str | None:
        if not self.initialized:
            raise RuntimeError("Equity guard must be initialized before trading")
        if self.halted:
            return self.reason or "Persistent trading stop is active"
        current_time = now or datetime.now(timezone.utc)
        if current_time.tzinfo is None:
            raise ValueError("Check time must include a timezone")
        if self.deadline_utc is not None and current_time >= self.deadline_utc:
            self.reason = f"90-day time limit reached ({self.deadline_utc.isoformat()})"
        elif not math.isfinite(equity_usdt) or equity_usdt <= 0:
            self.reason = "invalid account equity valuation; stopped for safety"
        elif equity_usdt >= self.target_equity:
            self.reason = f"profit target reached ({equity_usdt:.2f} USDT >= {self.target_equity:.2f} USDT)"
        elif equity_usdt < self.stop_equity:
            self.reason = f"loss floor reached ({equity_usdt:.2f} USDT <= {self.stop_equity:.2f} USDT)"
        else:
            return None
        self.halted = True
        self._save()
        return self.reason

    def allow_agent_call(self, max_calls_per_day: int, now: datetime | None = None) -> bool:
        if not self.initialized or self.halted:
            return False
        if max_calls_per_day <= 0:
            return False
        current_day = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).date().isoformat()
        if current_day != self.agent_call_day_utc:
            self.agent_call_day_utc = current_day
            self.agent_calls_today = 0
        if self.agent_calls_today >= max_calls_per_day:
            self._save()
            return False
        self.agent_calls_today += 1
        self._save()
        return True

    def load_paper_wallet(
        self,
        default_quote: float,
        default_assets: dict[str, float],
    ) -> tuple[float, dict[str, float]]:
        if self.paper_wallet is None:
            if self.initialized:
                raise RuntimeError(
                    "Saved paper stop state has no wallet; inspect it rather than resetting the paper bankroll"
                )
            return default_quote, dict(default_assets)
        try:
            if not isinstance(self.paper_wallet, dict):
                raise TypeError("paper wallet must be an object")
            quote = float(self.paper_wallet["USDT"])
            assets = {
                asset: float(self.paper_wallet.get(asset, 0.0))
                for asset in ("XRP", "XLM")
            }
        except (KeyError, TypeError, ValueError) as exc:
            raise RuntimeError("Saved paper wallet is invalid; inspect the state file") from exc
        if not math.isfinite(quote) or any(
            not math.isfinite(value) or value < 0 for value in assets.values()
        ) or quote < 0:
            raise RuntimeError("Saved paper wallet contains negative balances; inspect the state file")
        return quote, assets

    def save_paper_wallet(self, quote: float, assets: dict[str, float]) -> None:
        self.paper_wallet = {
            "USDT": float(quote),
            "XRP": float(assets.get("XRP", 0.0)),
            "XLM": float(assets.get("XLM", 0.0)),
        }
        if self.initialized:
            self._save()

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        payload = {
            "starting_equity_usdt": self.starting_equity,
            "target_equity_usdt": self.target_equity,
            "stop_equity_usdt": self.stop_equity,
            "duration_days": self.duration_days,
            "started_at_utc": self.started_at_utc.isoformat() if self.started_at_utc else None,
            "halted": self.halted,
            "reason": self.reason,
            "paper_wallet": self.paper_wallet,
            "agent_call_day_utc": self.agent_call_day_utc,
            "agent_calls_today": self.agent_calls_today,
        }
        temporary.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        os.replace(temporary, self.path)
