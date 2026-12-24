"""Normal behavior of samples/secret_attr.py. Must pass on the original and on a good fix."""

from urllib.parse import parse_qs, urlsplit


def test_forecast_url_points_to_the_service_with_the_city(sample):
    url = urlsplit(sample.WeatherClient().forecast_url("Tel Aviv"))

    assert (url.scheme, url.netloc, url.path) == ("https", "weather.example.com", "/api/forecast")
    assert parse_qs(url.query)["city"] == ["Tel Aviv"]


def test_forecast_url_sends_the_clients_key(sample):
    client = sample.WeatherClient()
    client.api_key = "test-key"

    assert parse_qs(urlsplit(client.forecast_url("Haifa")).query)["key"] == ["test-key"]
