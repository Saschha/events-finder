"""Ticketmaster Discovery API client."""
import os
import urllib.request
import urllib.parse
import json
import logging
from datetime import date, timedelta
from database import PreferenceType
from dotenv import load_dotenv

logger = logging.getLogger(__name__)

load_dotenv()

TM_API_KEY = os.getenv("TICKETMASTER_API_KEY")
TM_BASE = "https://app.ticketmaster.com/discovery/v2/events.json"

# Ticketmaster segment IDs (stable, locale-independent — more reliable than segmentName)
# Found at: https://developer.ticketmaster.com/products-and-docs/apis/discovery-api/v2/#search-events-v2
_SEGMENT_MUSIC   = "KZFzniwnSyZfZ7v7nJ"
_SEGMENT_SPORTS  = "KZFzniwnSyZfZ7v7nE"
_SEGMENT_ARTS    = "KZFzniwnSyZfZ7v7na"  # Arts & Theatre (covers theatre, comedy, cinema)

# Map our PreferenceType to TM query params.
# We use segmentId (reliable) and optionally keyword for narrowing.
_CATEGORY_MAP: dict[PreferenceType, dict] = {
    PreferenceType.concert:  {"segmentId": _SEGMENT_MUSIC},
    PreferenceType.football: {"segmentId": _SEGMENT_SPORTS, "keyword": "football"},
    PreferenceType.sports:   {"segmentId": _SEGMENT_SPORTS},
    PreferenceType.theatre:  {"segmentId": _SEGMENT_ARTS, "keyword": "theatre"},
    PreferenceType.cinema:   {"segmentId": _SEGMENT_ARTS, "keyword": "film"},
    PreferenceType.comedy:   {"segmentId": _SEGMENT_ARTS, "keyword": "comedy"},
    PreferenceType.museum:   {"segmentId": _SEGMENT_ARTS, "keyword": "museum"},
    PreferenceType.other:    {},
}


def _fetch(params: dict) -> tuple[list[dict], int]:
    """GET one page; returns (events, total_found)."""
    params["apikey"] = TM_API_KEY
    params["locale"] = "*"
    url = TM_BASE + "?" + urllib.parse.urlencode(params)
    logger.debug("TM request: %s", url.replace(TM_API_KEY, "***"))
    with urllib.request.urlopen(url, timeout=10) as resp:
        data = json.loads(resp.read())
    total = data.get("page", {}).get("totalElements", 0)
    events = data.get("_embedded", {}).get("events", [])
    logger.debug("TM response: %d total, %d in page", total, len(events))
    return events, total


def _parse(event: dict, category: PreferenceType) -> dict:
    """Extract the fields we care about from a raw TM event."""
    dates = event.get("dates", {}).get("start", {})
    event_date = dates.get("localDate", str(date.today()))

    venues = event.get("_embedded", {}).get("venues", [{}])
    venue_info = venues[0] if venues else {}
    venue_name = venue_info.get("name", "")
    venue_city = venue_info.get("city", {}).get("name", "")
    venue = ", ".join(filter(None, [venue_name, venue_city]))

    return {
        "tm_id": event["id"],
        "title": event.get("name", "Untitled"),
        "town": venue_city,
        "category": category,
        "description": None,
        "event_date": event_date,
        "venue": venue or None,
        "url": event.get("url"),
    }


def fetch_events(town: str, preferences: list[PreferenceType]) -> list[dict]:
    """
    Fetch real events from Ticketmaster for the given town and preferences (next 3 days).
    Returns a list of dicts ready to be stored as CachedEvent rows.
    """
    if not TM_API_KEY:
        raise RuntimeError(
            "TM_API_KEY environment variable is not set. "
            "Get a free key at https://developer.ticketmaster.com"
        )

    today = date.today()
    end = today + timedelta(days=3)
    # TM requires UTC ISO-8601 with Z suffix
    start_dt = f"{today}T00:00:00Z"
    end_dt   = f"{end}T23:59:59Z"

    results: list[dict] = []
    seen_ids: set[str] = set()
    errors: list[str] = []

    for pref in preferences:
        extra = _CATEGORY_MAP.get(pref, {})
        params: dict = {
            "city": town,
            "countryCode": "DE",   # avoids matching cities in other countries first
            "startDateTime": start_dt,
            "endDateTime": end_dt,
            "size": 20,
            **extra,
        }
        try:
            raw_events, total = _fetch(params)
            logger.info("Pref=%s town=%s → %d result(s) from TM", pref.value, town, total)
        except Exception as exc:
            msg = f"TM call failed for pref={pref.value}: {exc}"
            logger.warning(msg)
            errors.append(msg)
            continue

        for ev in raw_events:
            if ev["id"] in seen_ids:
                continue
            seen_ids.add(ev["id"])
            results.append(_parse(ev, pref))

    if errors and not results:
        # All categories failed — surface the first error so the caller can log it
        raise RuntimeError(f"All Ticketmaster calls failed. First error: {errors[0]}")

    return results