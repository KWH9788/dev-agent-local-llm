"""Independent World Bank Indicators v2 document retrieval for Track B."""

import argparse
import json
import math
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen


BASE = "https://api.worldbank.org/v2/ko"
GUIDE = "https://datahelpdesk.worldbank.org/knowledgebase/articles/898581-api-basic-call-structures"
TERMS = "https://data.worldbank.org/summary-terms-of-use"
INDICATORS = ("SP.POP.TOTL", "SP.DYN.LE00.IN")
OBSERVATIONS_PATH = "/_dev_agent/public-data/world-bank/observations"
OBSERVATION_FIELDS = ("country", "indicator", "year")
OBSERVATION_ERRORS = {400: "invalid_observation_query", 502: "invalid_or_unavailable_upstream", 504: "upstream_timeout"}
GENERATION_CACHE_LIMIT = 256 * 1024


def observation_fixture(query, value):
    """Encode a synthetic result with the public preview adapter's response shape."""
    if not isinstance(query, dict) or set(query) != set(OBSERVATION_FIELDS):
        raise ValueError("Provide the observation query fields")
    if value is None:
        return {"observations": []}
    if type(value) not in (int, float) or abs(value) > 10**15 or not math.isfinite(value):
        raise ValueError("Provide a finite observation value")
    return {"observations": [{**query, "value": value}]}


def read_rows(url):
    with urlopen(url, timeout=45) as response:
        payload = json.load(response)
    if len(payload) != 2 or not isinstance(payload[1], list) or len(payload[1]) != 1:
        raise ValueError(f"Expected one World Bank record from {url}")
    return payload[1][0]


def collect(indicator):
    metadata_url = f"{BASE}/indicator/{indicator}?source=2&format=json"
    sample_url = f"{BASE}/country/CAN/indicator/{indicator}?date=2019&source=2&format=json"
    metadata = read_rows(metadata_url)
    example = read_rows(sample_url)
    if (metadata["id"] != indicator or metadata["source"]["id"] != "2"
            or not metadata["name"] or example["indicator"]["id"] != indicator
            or example["countryiso3code"] != "CAN" or example["date"] != "2019"
            or example["value"] is None):
        raise ValueError(f"Inconsistent metadata or example for {indicator}")
    return {
        "indicator": indicator, "title": metadata["name"], "description": metadata["sourceNote"],
        "method": "GET", "endpoint": BASE + "/country/{country}/indicator/{indicator}",
        "required_path": ["country", "indicator"],
        "query": {"format": "json", "source": "2", "date": "YYYY or YYYY:YYYY (optional)"},
        "response_shape": "[pagination, observations]", "example_observation": example,
        "sources": {"metadata": metadata_url, "example": sample_url, "guide": GUIDE,
                    "terms": TERMS, "attribution": metadata["sourceOrganization"]},
    }


def refresh(path):
    documents = [collect(indicator) for indicator in INDICATORS]
    snapshot = {"api_version": "v2", "retrieved_at": datetime.now(timezone.utc).isoformat(),
                "documents": documents}
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as staging:
        temp_path = Path(staging) / "snapshot.json"
        temp_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
        temp_path.replace(path)
    return snapshot


def load_for_search(path):
    if path.exists():
        snapshot = json.loads(path.read_text(encoding="utf-8"))
        age = datetime.now(timezone.utc) - datetime.fromisoformat(snapshot["retrieved_at"])
        if timedelta(0) <= age < timedelta(days=7):
            return snapshot
    return refresh(path)


def search(snapshot, requirement):
    # Match Korean title words including common grammatical particles in the query.
    words = re.findall(r"[가-힣]+", requirement)
    stems = {re.sub(r"(에서|으로|을|를|의|이|가|과|와|은|는)$", "", word) for word in words}
    tokens = {word for word in stems if len(word) >= 2}
    codes = set(re.findall(r"[A-Z0-9]+(?:\.[A-Z0-9]+)+", requirement.upper()))
    results = []
    for document in snapshot["documents"]:
        title = document["title"].split("(")[0]
        if document["indicator"] in codes or any(token in title for token in tokens):
            results.append(document)
    return {"requirement": requirement, "api_version": snapshot["api_version"],
            "retrieved_at": snapshot["retrieved_at"], "documents": results}


def handoff(snapshot, document):
    references = []
    for requirement in document["content"]["requirements"]:
        query = requirement["title"] + " " + requirement["description"]
        references.append({"requirement_id": requirement["id"], **search(snapshot, query)})
    return {"document_id": document["document_id"], "version": document["version"],
            "references": references}


def verify_handoff(snapshot, document, received):
    expected = handoff(snapshot, document)
    # Ignore object key order while preserving JSON types, including true versus 1.
    if json.dumps(received, sort_keys=True) != json.dumps(expected, sort_keys=True):
        raise ValueError("Received references differ from the approved snapshot and source cache")
    return {"document_id": expected["document_id"], "version": expected["version"],
            "verified_requirements": len(expected["references"])}


def generation_context(path, document):
    """Build generation input from the local, operator-selected source snapshot."""
    with path.open("rb") as stream:
        raw = stream.read(GENERATION_CACHE_LIMIT + 1)
    if len(raw) > GENERATION_CACHE_LIMIT:
        raise ValueError("Official document snapshot is too large")
    snapshot = json.loads(raw)
    if (snapshot["api_version"] != "v2" or not isinstance(snapshot["documents"], list)
            or not snapshot["documents"]):
        raise ValueError("Unsupported official document snapshot")
    if datetime.fromisoformat(snapshot["retrieved_at"]).utcoffset() is None:
        raise ValueError("Official document retrieval time needs a timezone")
    references = handoff(snapshot, document)
    context = {"official_documents": references}
    matched = [item["requirement_id"] for item in references["references"] if item["documents"]]
    if matched:
        context["public_data_transport"] = {
            "requirement_ids": matched,
            "method": "GET",
            "path": OBSERVATIONS_PATH,
            "query": {"country": "uppercase three-letter country code",
                      "indicator": "World Bank indicator code from the reference",
                      "year": "four-digit year"},
            "response": {"observations": "empty array or one object with country, indicator, year and numeric value"},
            "errors": {"400": "invalid query", "502": "invalid or unavailable upstream", "504": "upstream timeout"},
        }
    return context


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("refresh")
    commands.add_parser("search").add_argument("requirement")
    commands.add_parser("handoff").add_argument("document", type=Path,
                                                help="JSON snapshot of an approved document")
    verify = commands.add_parser("verify-handoff", help="Compare received JSON with the original cache")
    verify.add_argument("document", type=Path)
    verify.add_argument("received", type=Path)
    args = parser.parse_args()
    if args.command == "refresh":
        snapshot = refresh(args.cache)
        result = {"retrieved_at": snapshot["retrieved_at"], "count": len(snapshot["documents"])}
    elif args.command == "handoff":
        document = json.loads(args.document.read_text(encoding="utf-8-sig"))
        result = handoff(load_for_search(args.cache), document)
    elif args.command == "verify-handoff":
        snapshot = json.loads(args.cache.read_text(encoding="utf-8"))
        document = json.loads(args.document.read_text(encoding="utf-8-sig"))
        received = json.loads(args.received.read_text(encoding="utf-8-sig"))
        result = verify_handoff(snapshot, document, received)
    else:
        result = search(load_for_search(args.cache), args.requirement)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
