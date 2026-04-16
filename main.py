import time
import schedule
from config import load_config
from kalshi_client import KalshiClient
from market_discovery import discover_markets
from trading_logic import evaluate_trades, execute_trades
from logger_setup import setup_logger

logger = setup_logger()


def run_trading_cycle():
    logger.info("=" * 60)
    logger.info("Starting trading cycle")

    try:
        config = load_config()
    except ValueError as e:
        logger.error(f"Configuration error: {e}")
        return

    client = KalshiClient(config)

    # Check balance
    try:
        balance = client.get_balance()
        logger.info(f"Account balance: {balance / 100:.2f} USD")
    except Exception as e:
        logger.error(f"Failed to fetch balance: {e}")
        if not config.dry_run:
            return

    # Get existing positions to avoid duplicates
    existing_tickers = set()
    try:
        positions = client.get_positions()
        existing_tickers = {
            p["ticker"] for p in positions if p.get("position", 0) != 0
        }
        if existing_tickers:
            logger.info(f"Existing positions in {len(existing_tickers)} markets")
    except Exception as e:
        logger.warning(f"Could not fetch positions: {e}")

    total_yes = 0
    total_no = 0

    for city in config.cities:
        logger.info(f"--- Processing {city} ---")
        forecast = config.get_weather(city)
        logger.info(f"Forecast for {city}: {forecast}°F")

        try:
            market_data = discover_markets(client, city)
        except Exception as e:
            logger.error(f"Market discovery failed for {city}: {e}")
            continue

        decisions = evaluate_trades(market_data, forecast, config, city)

        if not decisions:
            logger.info(f"No trades to make for {city}")
            continue

        placed = execute_trades(client, decisions, config.dry_run, existing_tickers)
        total_yes += placed["yes"]
        total_no += placed["no"]

    prefix = "[DRY RUN] " if config.dry_run else ""
    logger.info(
        f"{prefix}Trading cycle complete: {total_yes} YES, {total_no} NO "
        f"placed for {len(config.cities)} cities"
    )


def main():
    config = load_config()

    if config.dry_run:
        logger.info("*** DRY RUN MODE — no real orders will be placed ***")

    if config.run_frequency == 1:
        run_trading_cycle()
    else:
        interval_hours = 24 / config.run_frequency
        logger.info(
            f"Scheduled to run {config.run_frequency}x/day "
            f"(every {interval_hours:.1f} hours)"
        )
        schedule.every(interval_hours).hours.do(run_trading_cycle)
        run_trading_cycle()  # run immediately first
        while True:
            schedule.run_pending()
            time.sleep(60)


if __name__ == "__main__":
    main()
