from __future__ import annotations

import logging

from dotenv import load_dotenv

from .bot import TradingBot
from .config import Settings


def main() -> None:
    load_dotenv()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    settings = Settings.from_env()
    logging.getLogger(__name__).warning(
        "ZEUS mode=%s symbols=%s. The $1,000,000 target is aspirational, not guaranteed; crypto trading can lose the full budget.",
        settings.mode,
        ",".join(settings.symbols),
    )
    TradingBot(settings).run()


if __name__ == "__main__":
    main()
