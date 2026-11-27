# ZEUS — OKX XRP/XLM Spot Bot

A small, configurable example bot for the OKX **spot** markets `XRP/USDT` and `XLM/USDT`. It uses CCXT and a simple moving-average crossover strategy. This is educational software, not investment advice, and the sample strategy has not been shown to be profitable.

## Safety defaults

- `BOT_MODE=paper` is the default. It reads public market data and simulates orders locally; it does not use private account endpoints or submit orders.
- `BOT_MODE=demo` enables OKX demo trading. Use demo API credentials and verify the OKX demo account before proceeding.
- Live trading is disabled by default. It requires `BOT_MODE=live` **and** `LIVE_TRADING_CONFIRM=I_UNDERSTAND_LIVE_TRADING_RISKS`.
- Spot only: no margin, leverage, futures, or withdrawals. Configure API keys with trading permission only and never enable withdrawals.
- Starting bankroll defaults to 100 USDT. With both pairs enabled, the bot reserves a 50 USDT allocation for XRP and 50 USDT for XLM; it won't spend one pair's unused quote allocation on the other. The total open-asset cap is 100 USDT, with a 10 USDT order cap.
- Long-term objective: stop trading if account equity reaches 1,000,000 USDT, or after 90 days—whichever happens first. ZEUS also stops if equity falls below 50 USDT. All stops and the start time persist across restarts. These are boundaries, not promises or forecasts.
- Doubling every day is not implemented as a trading rule. From 100 USDT, daily doubling would require about 14 consecutive days of 100% returns to exceed one million USDT—an extreme, unrealistic expectation, not a result a bot can reliably produce. ZEUS will not increase risk or bypass limits to chase that rate.
- First demo/live startup requires a dedicated account with approximately 100 USDT and no other asset balances. Use a separate account/subaccount and API key with trading permission only; never grant withdrawals.

Crypto markets can move rapidly. Buys request a quote-currency cost cap from OKX; sells are sized using the latest ticker and their realized quote value can differ due to price movement. Fees are not included in the caps, and no market order guarantees a fill price. On the equity stop, ZEUS halts but does **not** liquidate holdings; review the account manually. It also halts if an order submission result is uncertain; check OKX order history before restarting to avoid duplicates. It does not ensure a strategy is profitable. Use paper/demo mode first and independently review all settings and code before any live use.

## Research scope

Without the opt-in Claude setting, ZEUS uses exchange candles and a simple moving-average crossover. With Claude enabled, the Claude Agent SDK sees only recent numeric candle closes, price, symbol, and timeframe. It has no tools, account access, API credentials, web browsing, shell, or filesystem access; invalid or failed responses become `hold`, and all deterministic budget/order caps still apply. It does not browse all internet/media, rank top traders, or copy trades. Media/trader research remains unimplemented until specific sources are approved, and must stay read-only rather than drive orders directly.

## Setup

The base bot requires Python 3.9 or newer. The optional Claude Agent SDK integration requires Python 3.10 or newer.

1. Create and activate a virtual environment using your preferred Python environment manager.
2. Install the project and its dependencies with `pip install .`.
3. Copy `.env.example` to `.env`. Leave `BOT_MODE=paper` for the default simulation. The bot loads `.env` automatically.
4. Start with `python -m xrp_xlm_bot`.

To enable Claude, use Python 3.10 or newer, install the optional extra with `pip install ".[claude]"`, then set `ZEUS_CLAUDE_AGENT_ENABLED=true`, `ANTHROPIC_API_KEY`, and an account-supported `ANTHROPIC_MODEL` in `.env`. Claude calls are optional and billable. The default allows at most four requests per UTC day and limits each request to an estimated $0.02 budget; provider estimates can overshoot.

Paper mode does not require API credentials. For demo mode, enter the OKX demo API key, secret, and passphrase in `.env`, then set `BOT_MODE=demo`. Do not reuse live credentials as demo credentials.

Live mode is intentionally gated. Claude-driven live mode additionally requires `ZEUS_CLAUDE_LIVE_CONFIRM` to match the value shown in `.env.example`. These confirmations do not make a strategy safe. Never commit `.env` or paste API credentials into source code.

## Configuration

| Variable | Default | Description |
| --- | --- | --- |
| `BOT_MODE` | `paper` | `paper`, `demo`, or `live` |
| `BOT_SYMBOLS` | `XRP/USDT,XLM/USDT` | Any subset of the two supported spot pairs |
| `BOT_TIMEFRAME` | `5m` | Candle timeframe fetched from OKX |
| `BOT_FAST_PERIOD` | `9` | Fast simple-moving-average period |
| `BOT_SLOW_PERIOD` | `21` | Slow simple-moving-average period; must exceed fast period |
| `BOT_POLL_SECONDS` | `30` | Delay between market-data checks |
| `BOT_MAX_ORDER_USDT` | `10` | Buy quote-cost cap; sell size is estimated from the latest ticker |
| `BOT_MAX_TOTAL_EXPOSURE_USDT` | `100` | Must not exceed the starting budget |
| `BOT_STARTING_BUDGET_USDT` | `100` | Total starting budget; split equally among enabled pairs |
| `BOT_PAPER_START_USDT` | `100` | Must match the starting budget |
| `ZEUS_CLAUDE_AGENT_ENABLED` | `false` | Enable Claude signal analysis; requires the optional SDK, API key, and model ID |
| `ANTHROPIC_API_KEY` | empty | Claude API key, read from `.env` |
| `ANTHROPIC_MODEL` | empty | Model identifier available to your Anthropic account |
| `ZEUS_MAX_CLAUDE_CALLS_PER_DAY` | `4` | Persistent maximum calls per UTC day |
| `OKX_API_KEY` | empty | Required only for demo/live |
| `OKX_SECRET` | empty | Required only for demo/live |
| `OKX_PASSWORD` | empty | Required only for demo/live; OKX API passphrase |
| `LIVE_TRADING_CONFIRM` | empty | Must equal the exact value shown in `.env.example` for live mode |
| `ZEUS_CLAUDE_LIVE_CONFIRM` | empty | Separate confirmation required only for Claude-driven live mode |

The strategy checks completed candles and only handles a crossover once per candle. The starting quote balance is split equally across enabled pairs; a buy signal is bounded by the pair allocation, order cap, available quote, and aggregate exposure. It does not force buys at startup: it waits for the configured strategy's signal. A sell signal's realized value can vary with market price. The bot may hold no position when first started, so a sell signal will then do nothing. In demo/live mode, the first run must begin with approximately the configured amount in freely available USDT and no other asset balances.

The persistent stop file is `.bot_state_paper.json`, `.bot_state_demo.json`, or `.bot_state_live.json` in the current directory. It stores the start time, stop state, AI request budget, and paper wallet. Do not delete it to bypass a stop. A fresh trading run requires manually reviewing/closing positions, restoring the intended starting allocation, and deliberately removing the corresponding state file. State files from older versions without a 90-day start time fail closed and need manual review before any reset.

## One-hour real-time paper test

Open `zeus-realtime-test.html` in a browser and select **Start 1-hour test**. The page reads public OKX 1-minute candles for XRP-USDT and XLM-USDT once per minute, then applies the local SMA fallback and simulates fills with the $100/$50/$50 limits. It uses no API key, account endpoints, or order placement, and automatically stops after one hour. This browser test does not call Claude and does not search other exchanges or websites. Fees and slippage are not modeled.

## Tests

Run the network-free unit tests with `python -m unittest discover -s tests`. They cover configuration guards, order sizing/error handling, exposure accounting, Claude response validation, the persistent $50/90-day stops, crossover signals, and risk limits. They do not prove the strategy is safe or profitable; live Claude API calls are not part of the test suite.
