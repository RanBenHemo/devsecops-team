"""A small client for the weather service."""

import urllib.parse


class WeatherClient:
    base_url = "https://weather.example.com/api"
    api_key = "wk_live_51HxQe2sV9pLmT"

    def forecast_url(self, city):
        query = urllib.parse.urlencode({"city": city, "key": self.api_key})
        return f"{self.base_url}/forecast?{query}"
