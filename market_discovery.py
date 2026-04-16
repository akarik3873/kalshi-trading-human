import re
from datetime import datetime, timezone
from logger_setup import setup_logger

logger = setup_logger()


def _today_date_str():
    """Return today's date in Kalshi ticker format, e.g. '26APR14'."""
    now = datetime.now(timezone.utc)
    return now.strftime("%y%b%d").upper()


def _parse_bracket_range(market):
    """Extract temperature range from a market's floor/ceiling strikes or subtitle."""
    floor_strike = market.get("floor_strike")
    cap_strike = market.get("cap_strike")

    if floor_strike is not None and cap_strike is not None:
        return (float(floor_strike), float(cap_strike))

    # Fallback: parse from ticker — the T{number} suffix is the floor temp
    ticker = market.get("ticker", "")
    match = re.search(r"-T(\d+)$", ticker)
    if match:
        floor = int(match.group(1))
        return (floor, floor + 1)

    # Fallback: try to parse from subtitle like "Between 52°F and 54°F"
    subtitle = market.get("subtitle", "") or market.get("title", "")
    nums = re.findall(r"(\d+)\s*°?F", subtitle)
    if len(nums) >= 2:
        return (int(nums[0]), int(nums[1]))
    if "or higher" in subtitle.lower() and len(nums) == 1:
        return (int(nums[0]), 200)  # open-ended upper bracket
    if "or lower" in subtitle.lower() and len(nums) == 1:
        return (-100, int(nums[0]))  # open-ended lower bracket

    return None


def discover_markets(client, city):
    """Fetch today's KXHIGH markets for a city and return structured bracket data."""
    series_ticker = f"KXHIGH{city}"
    today_str = _today_date_str()

    logger.info(f"Discovering markets for {city} (series={series_ticker}, date={today_str})")

    raw_markets = client.get_markets(series_ticker)
    if not raw_markets:
        logger.warning(f"No markets found for {series_ticker}")
        return None

    # Filter to today's event
    today_markets = [m for m in raw_markets if today_str in m.get("ticker", "")]
    if not today_markets:
        logger.warning(f"No markets for today ({today_str}) in {series_ticker}")
        return None

    # Extract event ticker from the first market
    event_ticker = today_markets[0].get("event_ticker", "")

    brackets = []
    for m in today_markets:
        rng = _parse_bracket_range(m)
        if rng is None:
            logger.debug(f"Could not parse range for {m.get('ticker')}, skipping")
            continue

        yes_price = m.get("yes_ask", m.get("last_price"))
        no_price = m.get("no_ask")

        # Compute no_price from yes_price if not directly available
        if no_price is None and yes_price is not None:
            no_price = 100 - yes_price
        if yes_price is None and no_price is not None:
            yes_price = 100 - no_price

        brackets.append({
            "ticker": m["ticker"],
            "range": rng,
            "yes_price": yes_price,
            "no_price": no_price,
        })

    brackets.sort(key=lambda b: b["range"][0])

    logger.info(f"Found {len(brackets)} brackets for {city}: "
                + ", ".join(f"{b['range']}" for b in brackets))

    return {
        "city": city,
        "event_ticker": event_ticker,
        "brackets": brackets,
    }
