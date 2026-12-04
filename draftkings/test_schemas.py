"""Offline tests for the /draftkings/* request schemas.

    python -m pytest draftkings/test_schemas.py -q
"""
import os
import sys

import pytest
from marshmallow import ValidationError

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from draftkings import refs, schemas  # noqa: E402

EVENT_LINK = "https://sportsbook.draftkings.com/event/was-wizards-%40-mia-heat/35122501"
LEAGUE_LINK = "https://sportsbook.draftkings.com/leagues/basketball/nba"


def errors(schema, data):
    with pytest.raises(ValidationError) as caught:
        schema().load(data)
    return caught.value.messages


def test_empty_schema_takes_no_param():
    assert schemas.EmptySchema().load({}) == {}
    assert "page" in errors(schemas.EmptySchema, {"page": "2"})


def test_leagues_list_sport_is_optional():
    assert schemas.LeaguesListSchema().load({}) == {"sport": None}
    assert schemas.LeaguesListSchema().load({"sport": "2"}) == {"sport": "2"}
    assert schemas.LeaguesListSchema().load({"sport": "Basketball"}) == {"sport": "basketball"}
    assert schemas.LeaguesListSchema().load({"sport": "https://sportsbook.draftkings.com/sports/soccer"}) == \
        {"sport": "soccer"}


@pytest.mark.parametrize("value", ["!!!", "https://example.com/sports/soccer"])
def test_leagues_list_rejects(value):
    assert "sport" in errors(schemas.LeaguesListSchema, {"sport": value})


def test_league_schema_accepts_id_slug_and_link():
    assert schemas.LeagueSchema().load({"league": "42648"}) == {"league": "42648"}
    assert schemas.LeagueSchema().load({"league": "NBA"}) == {"league": "nba"}
    assert schemas.LeagueSchema().load({"league": LEAGUE_LINK}) == {"league": "basketball/nba"}


def test_league_schema_rejects():
    assert errors(schemas.LeagueSchema, {}) == {"league": ["Missing data for required field."]}
    assert errors(schemas.LeagueSchema, {"league": "!!"}) == \
        {"league": ["pass a league id (42648), its slug (nba) or its link."]}
    assert "league" in errors(schemas.LeagueSchema, {"league": "https://example.com/leagues/basketball/nba"})
    assert "league_id" in errors(schemas.LeagueSchema, {"league": "42648", "league_id": "42648"})


def test_events_list_schema():
    assert schemas.EventsListSchema().load({"league": "42648"}) == \
        {"league": "42648", "category": None, "subcategory": None}
    assert schemas.EventsListSchema().load({"league": LEAGUE_LINK, "category": "Game Lines", "subcategory": "4511"}) == \
        {"league": "basketball/nba", "category": "game-lines", "subcategory": "4511"}
    assert "category" in errors(schemas.EventsListSchema, {"league": "42648", "category": "//"})
    assert "sort" in errors(schemas.EventsListSchema, {"league": "42648", "sort": "time"})


def test_event_schema_accepts_id_guid_and_link():
    assert schemas.EventSchema().load({"event": "35122501"}) == {"event": "35122501"}
    assert schemas.EventSchema().load({"event": EVENT_LINK}) == {"event": "35122501"}
    assert schemas.EventSchema().load({"event": "442156D5-FDC4-45D1-D165-08DEB4D6D015"}) == \
        {"event": "442156d5-fdc4-45d1-d165-08deb4d6d015"}


@pytest.mark.parametrize("value", ["", "abc", "https://example.com/event/x/35122501", LEAGUE_LINK])
def test_event_schema_rejects(value):
    assert "event" in errors(schemas.EventSchema, {"event": value})


def test_event_markets_schema():
    assert schemas.EventMarketsSchema().load({"event": EVENT_LINK, "subcategory": "Alternate Spread"}) == \
        {"event": "35122501", "category": None, "subcategory": "alternate-spread"}
    assert "subcategory" in errors(schemas.EventMarketsSchema, {"event": "35122501", "subcategory": "//"})


def test_events_odds_schema():
    assert schemas.EventsOddsSchema().load({"events": f"35122501, 35122502,{EVENT_LINK}"}) == \
        {"events": ["35122501", "35122502"]}
    assert errors(schemas.EventsOddsSchema, {"events": "35122501,abc"}) == \
        {"events": ["pass an event id (35122501) or its link."]}
    too_many = ",".join(str(n) for n in range(1, refs.MAX_BULK_EVENTS + 2))
    assert errors(schemas.EventsOddsSchema, {"events": too_many}) == \
        {"events": [f"at most {refs.MAX_BULK_EVENTS} events in one call."]}
    assert "events" in errors(schemas.EventsOddsSchema, {})


def test_events_live_schema():
    assert schemas.EventsLiveSchema().load({}) == {"sport": None}
    assert schemas.EventsLiveSchema().load({"sport": "Tennis"}) == {"sport": "tennis"}
    assert "sport" in errors(schemas.EventsLiveSchema, {"sport": "!!!"})


def test_events_search_schema():
    assert schemas.EventsSearchSchema().load({"query": "  lebron   james "}) == {"query": "lebron james", "sport": None}
    assert schemas.EventsSearchSchema().load({"query": "lakers", "sport": "2"}) == {"query": "lakers", "sport": "2"}
    assert "query" in errors(schemas.EventsSearchSchema, {})
    assert "query" in errors(schemas.EventsSearchSchema, {"query": ""})
    assert "query" in errors(schemas.EventsSearchSchema, {"query": "x" * 101})
    assert "page" in errors(schemas.EventsSearchSchema, {"query": "lakers", "page": "2"})


def test_suggestions_schema():
    assert schemas.SuggestionsSchema().load({"query": "lak"}) == {"query": "lak"}
    assert "query" in errors(schemas.SuggestionsSchema, {"query": ""})


def test_market_history_schema():
    assert schemas.MarketHistorySchema().load({"market": "1_87504101"}) == {"market": "1_87504101", "window": None}
    assert schemas.MarketHistorySchema().load({"market": "392278560", "window": "1D"}) == \
        {"market": "392278560", "window": "1D"}
    assert schemas.MarketHistorySchema().load({"market": "1_87504101", "window": "1w"})["window"] == "1W"
    assert schemas.MarketHistorySchema().load({"market": "1_87504101", "window": "1m"})["window"] == "1M"
    assert schemas.MarketHistorySchema().load({"market": "352820195", "window": "ALL"})["window"] == "ALL"
    assert errors(schemas.MarketHistorySchema, {"market": "1_87504101", "window": "3m"}) == \
        {"window": ["Must be one of: 1d, 1w, 1m, all."]}
    assert "market" in errors(schemas.MarketHistorySchema, {"market": "!!"})


def test_every_field_has_a_description():
    for name in dir(schemas):
        schema = getattr(schemas, name)
        if isinstance(schema, type) and issubclass(schema, schemas.BaseSchema) and schema is not schemas.BaseSchema:
            for field_name, field in schema().fields.items():
                assert field.metadata.get("description"), f"{name}.{field_name}"


def test_parlays_take_a_league_or_an_event():
    assert schemas.EventParlaysSchema().load({"league": "nba"}) == {"league": "nba", "event": None}
    assert schemas.EventParlaysSchema().load({"league": LEAGUE_LINK}) == {"league": "basketball/nba", "event": None}
    assert schemas.EventParlaysSchema().load({"event": EVENT_LINK}) == {"league": None, "event": "35122501"}


def test_parlays_want_exactly_one_of_league_and_event():
    assert errors(schemas.EventParlaysSchema, {}) == \
        {"league": ["pass `league` (a league's next games) or `event` (one game)."]}
    assert errors(schemas.EventParlaysSchema, {"league": "nba", "event": "35122501"}) == \
        {"league": ["pass `league` or `event`, not both."]}
    assert "event" in errors(schemas.EventParlaysSchema, {"event": "abc"})
    assert "league" in errors(schemas.EventParlaysSchema, {"league": "!!"})
