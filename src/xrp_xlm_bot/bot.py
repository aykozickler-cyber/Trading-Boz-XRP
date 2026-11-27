from __future__ import annotations

import logging
import time
from typing import Any

import ccxt

from .config import Settings
from .claude_agent import ClaudeDecisionAgent, ClaudeDecisionError
from .equity import EquityGuard
from .risk import allowed_buy_quote
from .strategy import crossover_signal

logger = logging.getLogger(__name__)
BOT_NAME = "ZEUS"


class OrderSubmissionError(RuntimeError):
    """An order request failed or timed out; its exchange-side status may be unknown."""


class StartupSafetyError(RuntimeError):
    """The account does not match the configured isolated starting bankroll."""


class TradingBot:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.agent = (
            ClaudeDecisionAgent(settings.anthropic_api_key, settings.anthropic_model)
            if settings.claude_agent_enabled
            else None
        )
        options: dict[str, Any] = {
            "enableRateLimit": True,
            "options": {"defaultType": "spot"},
        }
        if settings.mode in {"demo", "live"}:
            options.update(
                {
                    "apiKey": settings.api_key,
                    "secret": settings.secret,
                    "password": settings.password,
                }
            )
        self.exchange = ccxt.okx(options)
        if settings.mode == "demo":
            self.exchange.set_sandbox_mode(True)

        state_path = f".bot_state_{settings.mode}.json"
        self.equity_guard = EquityGuard(settings.starting_budget_usdt, state_path)
        default_assets = {asset: 0.0 for asset in ("XRP", "XLM")}
        if settings.mode == "paper":
            self.paper_quote, self.paper_assets = self.equity_guard.load_paper_wallet(
                settings.paper_start_usdt,
                default_assets,
            )
        else:
            self.paper_quote = settings.paper_start_usdt
            self.paper_assets = default_assets
        self.last_candle: dict[str, int] = {}

    def _validate_markets(self) -> None:
        if self.settings.timeframe not in (self.exchange.timeframes or {}):
            raise ValueError(f"Unsupported OKX candle timeframe: {self.settings.timeframe}")
        markets = self.exchange.load_markets()
        for symbol in self.settings.symbols:
            market = markets.get(symbol)
            if not market or not market.get("spot"):
                raise ValueError(f"{symbol} is not available as an OKX spot market")
            if market.get("active") is False:
                raise ValueError(f"{symbol} is currently inactive on OKX")

    def _balance_snapshot(
        self,
    ) -> tuple[float, dict[str, float], dict[str, float], float, dict[str, float]]:
        if self.settings.mode == "paper":
            free_assets = dict(self.paper_assets)
            total_assets = {asset: self.paper_assets.get(asset, 0.0) for asset in ("XRP", "XLM")}
            return self.paper_quote, free_assets, total_assets, self.paper_quote, {}

        balance = self.exchange.fetch_balance()
        free = balance.get("free") or {}
        total = balance.get("total") or {}
        quote_free = float(free.get("USDT") or 0.0)
        free_assets = {
            symbol.split("/")[0]: float(free.get(symbol.split("/")[0]) or 0.0)
            for symbol in self.settings.symbols
        }
        total_assets = {asset: float(total.get(asset) or 0.0) for asset in ("XRP", "XLM")}
        quote_total = float(total.get("USDT") or 0.0)
        other_assets = {
            asset: float(amount or 0.0)
            for asset, amount in total.items()
            if asset not in {"USDT", "XRP", "XLM"} and float(amount or 0.0) > 0
        }
        return quote_free, free_assets, total_assets, quote_total, other_assets

    def _price_snapshot(self) -> dict[str, float]:
        valuation_symbols = ("XRP/USDT", "XLM/USDT")
        return {
            symbol: float(self.exchange.fetch_ticker(symbol)["last"])
            for symbol in valuation_symbols
        }

    @staticmethod
    def _estimated_exposure(total_assets: dict[str, float], prices: dict[str, float]) -> float:
        return sum(
            total_assets.get(asset, 0.0) * prices[f"{asset}/USDT"]
            for asset in ("XRP", "XLM")
        )

    def _validate_initial_account(
        self,
        quote_free: float,
        quote_total: float,
        total_assets: dict[str, float],
        prices: dict[str, float],
        other_assets: dict[str, float],
    ) -> float:
        base_exposure = self._estimated_exposure(total_assets, prices)
        tolerance = max(0.01, self.settings.starting_budget_usdt * 0.01)
        if abs(quote_total - self.settings.starting_budget_usdt) > tolerance:
            raise StartupSafetyError(
                "First demo/live startup requires a dedicated account with approximately "
                f"{self.settings.starting_budget_usdt:.2f} USDT and no unrelated funds"
            )
        if quote_free < self.settings.starting_budget_usdt - tolerance:
            raise StartupSafetyError("The starting USDT budget must be freely available, not locked")
        if base_exposure > 0.01:
            raise StartupSafetyError(
                "First demo/live startup requires no pre-existing XRP/XLM holdings; "
                "use a dedicated account for this bot's $100 allocation"
            )
        if other_assets:
            raise StartupSafetyError(
                "First demo/live startup requires no other asset balances; "
                "use a clean dedicated account for the bot"
            )
        equity = quote_total + base_exposure
        try:
            self.equity_guard.initialize(equity)
        except ValueError as exc:
            raise StartupSafetyError(str(exc)) from exc
        return equity

    def _place(self, symbol: str, side: str, amount: float, price: float) -> float:
        if amount <= 0:
            return 0.0
        if self.settings.mode == "paper":
            base = symbol.split("/")[0]
            quote_amount = amount * price
            if side == "buy":
                self.paper_quote -= quote_amount
                self.paper_assets[base] += amount
            else:
                self.paper_quote += quote_amount
                self.paper_assets[base] -= amount
            self.equity_guard.save_paper_wallet(self.paper_quote, self.paper_assets)
            logger.info("PAPER %s %s amount=%s price=%s", side.upper(), symbol, amount, price)
            return amount

        logger.warning("Submitting %s market order: %s amount=%s", side, symbol, amount)
        try:
            order = self.exchange.create_order(symbol, "market", side, amount)
        except Exception as exc:
            raise OrderSubmissionError(
                f"Could not confirm {side} order for {symbol}; inspect OKX orders before restarting"
            ) from exc
        filled = float(order.get("filled") or 0.0)
        if filled > 0:
            return min(amount, filled)
        status = str(order.get("status") or "").lower()
        if status in {"rejected", "canceled", "cancelled", "expired", "closed"}:
            logger.warning("OKX returned a %s order with no fills for %s", status, symbol)
            return 0.0
        raise OrderSubmissionError(
            f"OKX returned no confirmed fill for {symbol}; inspect order history before restarting"
        )

    def _base_amount_for_quote(self, symbol: str, quote_size: float, price: float) -> float:
        raw_amount = quote_size / price
        amount = float(self.exchange.amount_to_precision(symbol, raw_amount))
        market = self.exchange.market(symbol)
        limits = market.get("limits") or {}
        amount_limits = limits.get("amount") or {}
        cost_limits = limits.get("cost") or {}
        if amount_limits.get("min") is not None and amount < float(amount_limits["min"]):
            logger.info("Skipping %s: order is below minimum amount", symbol)
            return 0.0
        if cost_limits.get("min") is not None and amount * price < float(cost_limits["min"]):
            logger.info("Skipping %s: order is below minimum cost", symbol)
            return 0.0
        if amount * price > quote_size + max(1e-8, quote_size * 1e-8):
            logger.warning("Skipping %s: rounded order would exceed its quote cap", symbol)
            return 0.0
        return amount

    def _buy_for_quote(self, symbol: str, quote_size: float, price: float) -> tuple[float, float]:
        if self.settings.mode == "paper":
            amount = self._base_amount_for_quote(symbol, quote_size, price)
            if amount <= 0:
                return 0.0, 0.0
            self._place(symbol, "buy", amount, price)
            return amount, amount * price

        cost = float(self.exchange.cost_to_precision(symbol, quote_size))
        if cost <= 0 or cost > quote_size:
            logger.warning("Skipping %s: quote precision would exceed the buy cap", symbol)
            return 0.0, 0.0
        market = self.exchange.market(symbol)
        minimum_cost = ((market.get("limits") or {}).get("cost") or {}).get("min")
        if minimum_cost is not None and cost < float(minimum_cost):
            logger.info("Skipping %s: order is below minimum cost", symbol)
            return 0.0, 0.0

        logger.warning("Submitting quote-capped market buy: %s cost=%s USDT", symbol, cost)
        try:
            order = self.exchange.create_order(
                symbol,
                "market",
                "buy",
                cost,
                params={"tgtCcy": "quote_ccy", "cost": cost},
            )
        except Exception as exc:
            raise OrderSubmissionError(
                f"Could not confirm buy order for {symbol}; inspect OKX orders before restarting"
            ) from exc

        filled = float(order.get("filled") or 0.0)
        actual_quote = float(order.get("cost") or 0.0)
        if filled <= 0:
            status = str(order.get("status") or "").lower()
            if status in {"rejected", "canceled", "cancelled", "expired", "closed"}:
                logger.warning("OKX returned a %s buy with no fills for %s", status, symbol)
                return 0.0, 0.0
            raise OrderSubmissionError(
                f"OKX returned no confirmed fill for {symbol}; inspect order history before restarting"
            )
        if actual_quote <= 0:
            actual_quote = min(cost, filled * price)
        return filled, actual_quote

    def _validate_startup(self) -> None:
        for attempt in range(3):
            try:
                self._validate_markets()
                return
            except ccxt.NetworkError:
                if attempt == 2:
                    raise
                delay = 2 ** attempt
                logger.warning("OKX market metadata unavailable; retrying in %s seconds", delay)
                time.sleep(delay)

    def _process_symbol(
        self,
        symbol: str,
        price: float,
        quote_free: float,
        assets: dict[str, float],
        exposure: float,
        asset_exposures: dict[str, float] | None = None,
        other_reserved_quote: float = 0.0,
    ) -> tuple[float, float, dict[str, float]]:
        rows = self.exchange.fetch_ohlcv(
            symbol,
            timeframe=self.settings.timeframe,
            limit=self.settings.slow_period + 3,
        )
        completed = rows[:-1]
        if len(completed) < self.settings.slow_period + 1:
            return quote_free, exposure, assets

        candle_timestamp = int(completed[-1][0])
        if self.last_candle.get(symbol) == candle_timestamp:
            return quote_free, exposure, assets
        closes = [float(row[4]) for row in completed]
        if self.agent is None:
            signal = crossover_signal(closes, self.settings.fast_period, self.settings.slow_period)
        elif not self.equity_guard.allow_agent_call(self.settings.claude_max_calls_per_day):
            signal = "hold"
            logger.info("Claude call budget exhausted; %s holds", symbol)
        else:
            try:
                signal, reason = self.agent.decide(
                    symbol,
                    self.settings.timeframe,
                    price,
                    closes,
                )
                logger.info("Claude analysis %s: %s (%s)", symbol, signal, reason)
            except ClaudeDecisionError as exc:
                logger.warning("Claude returned no usable decision for %s; holding: %s", symbol, exc)
                signal = "hold"
        base = symbol.split("/")[0]
        if asset_exposures is None:
            asset_exposures = {base: max(0.0, assets.get(base, 0.0)) * price}
        current_asset_exposure = max(
            0.0,
            asset_exposures.get(base, max(0.0, assets.get(base, 0.0)) * price),
        )
        per_asset_budget = self.settings.starting_budget_usdt / len(self.settings.symbols)

        if signal == "buy":
            global_quote_size = allowed_buy_quote(
                requested_usdt=self.settings.max_order_usdt,
                available_usdt=max(0.0, quote_free - other_reserved_quote),
                current_exposure_usdt=exposure,
                max_order_usdt=self.settings.max_order_usdt,
                max_total_exposure_usdt=self.settings.max_total_exposure_usdt,
            )
            asset_room = max(0.0, per_asset_budget - current_asset_exposure)
            quote_size = min(global_quote_size, asset_room)
            amount, actual_quote = self._buy_for_quote(symbol, quote_size, price) if quote_size > 0 else (0.0, 0.0)
            if amount > 0:
                quote_free -= actual_quote
                exposure += actual_quote
                asset_exposures[base] = current_asset_exposure + actual_quote
                assets[base] = assets.get(base, 0.0) + amount

        elif signal == "sell":
            sell_quote = min(
                max(0.0, assets.get(base, 0.0)) * price,
                self.settings.max_order_usdt,
            )
            amount = self._base_amount_for_quote(symbol, sell_quote, price) if sell_quote > 0 else 0.0
            if amount > 0:
                filled = self._place(symbol, "sell", amount, price)
                actual_quote = filled * price
                quote_free += actual_quote
                exposure = max(0.0, exposure - actual_quote)
                asset_exposures[base] = max(0.0, current_asset_exposure - actual_quote)
                assets[base] = max(0.0, assets.get(base, 0.0) - filled)

        self.last_candle[symbol] = candle_timestamp
        logger.info("%s signal=%s price=%s exposure≈%.2f USDT", symbol, signal, price, exposure)
        return quote_free, exposure, assets

    def run(self) -> None:
        try:
            self._validate_startup()
            logger.info(
                "%s started on OKX %s spot for %s; budget=%.2f USDT (%.2f per pair), "
                "target=%.2f USDT, stop=%.2f USDT, horizon=%s days, per-order cap=%.2f USDT",
                BOT_NAME,
                self.settings.mode,
                ", ".join(self.settings.symbols),
                self.settings.starting_budget_usdt,
                self.settings.starting_budget_usdt / len(self.settings.symbols),
                self.equity_guard.target_equity,
                self.equity_guard.stop_equity,
                self.equity_guard.duration_days,
                self.settings.max_order_usdt,
            )
            if self.agent is not None:
                logger.warning(
                    "ZEUS Claude mode is enabled with a maximum of %s calls per UTC day; "
                    "the agent has no tools or account access",
                    self.settings.claude_max_calls_per_day,
                )
            while True:
                try:
                    prices = self._price_snapshot()
                    quote_free, assets, total_assets, quote_total, other_assets = self._balance_snapshot()
                    exposure = self._estimated_exposure(total_assets, prices)
                    equity = quote_total + exposure
                    if not self.equity_guard.initialized:
                        if self.settings.mode != "paper":
                            equity = self._validate_initial_account(
                                quote_free, quote_total, total_assets, prices, other_assets
                            )
                        else:
                            self.equity_guard.initialize(equity)
                            self.equity_guard.save_paper_wallet(self.paper_quote, self.paper_assets)
                    stop_reason = self.equity_guard.check(equity)
                    if stop_reason:
                        logger.critical("Autonomous trading stopped: %s", stop_reason)
                        break

                    asset_exposures = {
                        asset: max(0.0, total_assets.get(asset, 0.0)) * prices[f"{asset}/USDT"]
                        for asset in ("XRP", "XLM")
                    }
                    allocations = self.settings.starting_budget_usdt / len(self.settings.symbols)
                    for symbol in self.settings.symbols:
                        base = symbol.split("/")[0]
                        other_reserved_quote = sum(
                            max(0.0, allocations - asset_exposures.get(other.split("/")[0], 0.0))
                            for other in self.settings.symbols
                            if other != symbol
                        )
                        quote_free, exposure, assets = self._process_symbol(
                            symbol,
                            prices[symbol],
                            quote_free,
                            assets,
                            exposure,
                            asset_exposures,
                            other_reserved_quote,
                        )
                except OrderSubmissionError as exc:
                    logger.critical("Trading halted: %s", exc)
                    break
                except StartupSafetyError as exc:
                    logger.critical("Trading not started: %s", exc)
                    break
                except (ccxt.NetworkError, ccxt.ExchangeError) as exc:
                    logger.error("OKX request failed during this cycle: %s", exc)
                except Exception:
                    logger.exception("Unexpected cycle error; continuing without stopping the bot")
                time.sleep(self.settings.poll_seconds)
        except KeyboardInterrupt:
            logger.info("Shutdown requested; stopping without submitting additional orders")
        finally:
            self.exchange.close()
