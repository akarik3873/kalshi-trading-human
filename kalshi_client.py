import time
import base64
import requests
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from logger_setup import setup_logger

logger = setup_logger()

BASE_URL = "https://trading-api.kalshi.com/trade-api/v2"


class KalshiClient:
    def __init__(self, config):
        self.api_key_id = config.api_key_id
        self.private_key = self._load_private_key(config.private_key_b64)
        self.session = requests.Session()

    def _load_private_key(self, key_b64):
        # Ensure proper base64 padding
        key_b64 = key_b64.strip()
        padding_needed = 4 - len(key_b64) % 4
        if padding_needed != 4:
            key_b64 += "=" * padding_needed
        # Decode base64 to DER bytes and load directly
        der_bytes = base64.b64decode(key_b64)
        return serialization.load_der_private_key(der_bytes, password=None)

    def _sign_request(self, method, path):
        timestamp = str(int(time.time()))
        message = timestamp + method.upper() + path
        signature = self.private_key.sign(
            message.encode("utf-8"),
            padding.PSS(
                mgf=padding.MGF1(hashes.SHA256()),
                salt_length=padding.PSS.MAX_LENGTH,
            ),
            hashes.SHA256(),
        )
        return {
            "KALSHI-ACCESS-KEY": self.api_key_id,
            "KALSHI-ACCESS-TIMESTAMP": timestamp,
            "KALSHI-ACCESS-SIGNATURE": base64.b64encode(signature).decode("utf-8"),
            "Content-Type": "application/json",
        }

    def _request(self, method, path, params=None, json_body=None):
        headers = self._sign_request(method, path)
        url = BASE_URL + path

        for attempt in range(3):
            try:
                resp = self.session.request(
                    method, url, headers=headers, params=params, json=json_body
                )
                if resp.status_code == 429:
                    wait = 2 ** attempt * 5
                    logger.warning(f"Rate limited, retrying in {wait}s")
                    time.sleep(wait)
                    headers = self._sign_request(method, path)
                    continue
                resp.raise_for_status()
                return resp.json()
            except requests.exceptions.HTTPError as e:
                logger.error(f"Kalshi API error {resp.status_code}: {resp.text}")
                raise
            except requests.exceptions.RequestException as e:
                logger.error(f"Request failed: {e}")
                if attempt < 2:
                    time.sleep(2 ** attempt)
                    headers = self._sign_request(method, path)
                    continue
                raise

    def get_markets(self, series_ticker, status="open"):
        markets = []
        cursor = None
        while True:
            params = {"series_ticker": series_ticker, "status": status, "limit": 200}
            if cursor:
                params["cursor"] = cursor
            data = self._request("GET", "/markets", params=params)
            markets.extend(data.get("markets", []))
            cursor = data.get("cursor")
            if not cursor:
                break
        return markets

    def get_event(self, event_ticker):
        return self._request("GET", f"/events/{event_ticker}")

    def get_market(self, ticker):
        data = self._request("GET", f"/markets/{ticker}")
        return data.get("market", data)

    def place_order(self, ticker, side, count, price):
        payload = {
            "ticker": ticker,
            "action": "buy",
            "side": side,
            "count": count,
            "type": "limit",
        }
        if side == "yes":
            payload["yes_price"] = price
        else:
            payload["no_price"] = price

        return self._request("POST", "/portfolio/orders", json_body=payload)

    def get_positions(self):
        positions = []
        cursor = None
        while True:
            params = {"limit": 200}
            if cursor:
                params["cursor"] = cursor
            data = self._request("GET", "/portfolio/positions", params=params)
            positions.extend(data.get("market_positions", []))
            cursor = data.get("cursor")
            if not cursor:
                break
        return positions

    def get_balance(self):
        data = self._request("GET", "/portfolio/balance")
        return data.get("balance", 0)
