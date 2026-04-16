import os
from dotenv import load_dotenv


class Config:
    def __init__(self):
        load_dotenv()

        # Kalshi credentials
        self.api_key_id = self._require("KALSHI_API_KEY_ID")
        self.private_key_b64 = self._require("KALSHI_PRIVATE_KEY")

        # Cities
        cities_raw = self._require("CITIES")
        self.cities = [c.strip().upper() for c in cities_raw.split(",") if c.strip()]
        if not self.cities:
            raise ValueError("CITIES must contain at least one city code")

        # Per-city weather forecasts and contract counts
        self._weather = {}
        self._yes_contracts = {}
        self._no_contracts = {}

        for city in self.cities:
            weather_val = self._require(f"WEATHER_{city}")
            self._weather[city] = int(weather_val)

            yes_val = os.getenv(f"YES_CONTRACTS_{city}", "5")
            self._yes_contracts[city] = int(yes_val)

            no_val = os.getenv(f"NO_CONTRACTS_{city}", "5")
            self._no_contracts[city] = int(no_val)

        # Trading parameters
        self.buy_cap = int(os.getenv("BUY_CAP", "30"))
        if not 1 <= self.buy_cap <= 99:
            raise ValueError(f"BUY_CAP must be between 1 and 99, got {self.buy_cap}")

        # Execution
        self.run_frequency = int(os.getenv("RUN_FREQUENCY", "1"))
        if self.run_frequency < 1:
            raise ValueError(f"RUN_FREQUENCY must be >= 1, got {self.run_frequency}")

        self.dry_run = os.getenv("DRY_RUN", "true").lower() == "true"

    def _require(self, key):
        val = os.getenv(key)
        if val is None:
            raise ValueError(f"Missing required environment variable: {key}")
        return val

    def get_weather(self, city):
        return self._weather[city]

    def get_yes_contracts(self, city):
        return self._yes_contracts[city]

    def get_no_contracts(self, city):
        return self._no_contracts[city]


def load_config():
    return Config()
