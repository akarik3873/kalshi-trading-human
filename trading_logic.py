from logger_setup import setup_logger

logger = setup_logger()

DISTANCE_THRESHOLD = 2  # minimum degrees away to buy NO


def _bracket_contains(bracket_range, temp):
    """Check if a temperature falls within a bracket's range (inclusive on floor)."""
    floor, cap = bracket_range
    return floor <= temp <= cap


def _bracket_midpoint(bracket_range):
    return (bracket_range[0] + bracket_range[1]) / 2


def evaluate_trades(market_data, forecast_temp, config, city):
    """Determine which trades to make for a city.

    Returns a list of trade decisions:
      [{"ticker": ..., "side": "yes"/"no", "count": N, "price": P, "reason": ...}, ...]
    """
    if market_data is None:
        logger.warning(f"No market data for {city}, skipping")
        return []

    brackets = market_data["brackets"]
    buy_cap = config.buy_cap
    yes_count = config.get_yes_contracts(city)
    no_count = config.get_no_contracts(city)
    decisions = []

    # Find the YES bracket (the one containing the forecast)
    yes_bracket = None
    for b in brackets:
        if _bracket_contains(b["range"], forecast_temp):
            yes_bracket = b
            break

    if yes_bracket:
        price = yes_bracket["yes_price"]
        if price is not None and price <= buy_cap:
            decisions.append({
                "ticker": yes_bracket["ticker"],
                "side": "yes",
                "count": yes_count,
                "price": price,
                "reason": f"Forecast {forecast_temp}°F in range {yes_bracket['range']}",
            })
        elif price is not None:
            logger.warning(
                f"SKIP {yes_bracket['ticker']} YES @ {price}¢ > cap {buy_cap}¢"
            )
        else:
            logger.warning(f"No YES price available for {yes_bracket['ticker']}")
    else:
        logger.warning(
            f"No bracket contains forecast {forecast_temp}°F for {city}"
        )

    # Find NO brackets (distance >= threshold from forecast)
    for b in brackets:
        if yes_bracket and b["ticker"] == yes_bracket["ticker"]:
            continue

        midpoint = _bracket_midpoint(b["range"])
        distance = abs(midpoint - forecast_temp)

        if distance < DISTANCE_THRESHOLD:
            logger.info(
                f"SKIP NO {b['ticker']}: distance {distance:.1f}°F < {DISTANCE_THRESHOLD}°F threshold"
            )
            continue

        price = b["no_price"]
        if price is not None and price <= buy_cap:
            decisions.append({
                "ticker": b["ticker"],
                "side": "no",
                "count": no_count,
                "price": price,
                "reason": f"Distance {distance:.1f}°F from forecast {forecast_temp}°F",
            })
        elif price is not None:
            logger.warning(f"SKIP {b['ticker']} NO @ {price}¢ > cap {buy_cap}¢")
        else:
            logger.warning(f"No NO price available for {b['ticker']}")

    return decisions


def execute_trades(client, decisions, dry_run, existing_positions=None):
    """Execute trade decisions, respecting dry_run and avoiding duplicate positions."""
    if existing_positions is None:
        existing_positions = set()

    placed = {"yes": 0, "no": 0}

    for d in decisions:
        ticker = d["ticker"]
        side = d["side"]
        count = d["count"]
        price = d["price"]

        # Skip if we already have a position in this market
        if ticker in existing_positions:
            logger.info(f"SKIP {ticker} {side.upper()}: already have a position")
            continue

        if dry_run:
            logger.info(
                f"[DRY RUN] Would BUY {side.upper()} {count}x {ticker} @ {price}¢ — {d['reason']}"
            )
            placed[side] += 1
            continue

        try:
            result = client.place_order(ticker, side, count, price)
            order_id = result.get("order", {}).get("order_id", "unknown")
            logger.info(
                f"BUY {side.upper()} {count}x {ticker} @ {price}¢ — order {order_id}"
            )
            placed[side] += 1
        except Exception as e:
            logger.error(f"Failed to place {side.upper()} order on {ticker}: {e}")

    return placed
