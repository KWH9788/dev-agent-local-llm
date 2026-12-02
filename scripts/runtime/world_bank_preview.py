"""Read one public World Bank observation for the trusted preview gateway."""
import http.client
import json
import re
import sys
from urllib.parse import parse_qs, urlencode


PATH = "/_dev_agent/public-data/world-bank/observations"
HOST = "api.worldbank.org"
MAX_BYTES = 128 * 1024


def observations(query):
    try:
        fields = parse_qs(query, keep_blank_values=True, strict_parsing=True, max_num_fields=3)
        country, = fields.pop("country")
        indicator, = fields.pop("indicator")
        year, = fields.pop("year")
        if (fields or not re.fullmatch(r"[A-Z]{3}", country)
                or not re.fullmatch(r"[A-Z0-9]+(?:\.[A-Z0-9]+)+", indicator)
                or len(indicator) > 40 or not re.fullmatch(r"[1-9][0-9]{3}", year)):
            raise ValueError()
    except (KeyError, ValueError):
        return 400, {"error": "invalid_observation_query"}

    params = urlencode({"date": year, "source": 2, "format": "json", "per_page": 1})
    connection = http.client.HTTPSConnection(HOST, timeout=5)
    try:
        connection.request("GET", f"/v2/ko/country/{country}/indicator/{indicator}?{params}",
                           headers={"Accept": "application/json"})
        response = connection.getresponse()
        if response.status != 200 or response.headers.get_content_type() != "application/json":
            raise ValueError()
        raw = response.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError()
        page, rows = json.loads(raw)
        if not isinstance(page, dict) or type(page.get("total")) is not int:
            raise ValueError()
        if rows in (None, []) and page["total"] == 0:
            return 200, {"observations": []}
        if not isinstance(rows, list) or len(rows) != 1 or page["total"] != 1:
            raise ValueError()
        row, = rows
        if (row["countryiso3code"] != country or row["indicator"]["id"] != indicator
                or row["date"] != year):
            raise ValueError()
        value = row["value"]
        if value is None:
            return 200, {"observations": []}
        if type(value) not in (int, float):
            raise ValueError()
        # A bare NaN or an overflowing JSON number must not reach the browser.
        json.dumps(value, allow_nan=False)
        return 200, {"observations": [{"country": country, "indicator": indicator, "year": year,
                                        "value": value}]}
    except TimeoutError:
        return 504, {"error": "upstream_timeout"}
    except (OSError, http.client.HTTPException, ValueError, TypeError, KeyError, RecursionError):
        return 502, {"error": "invalid_or_unavailable_upstream"}
    finally:
        connection.close()


if __name__ == "__main__":
    print(json.dumps(observations(json.load(sys.stdin))))
