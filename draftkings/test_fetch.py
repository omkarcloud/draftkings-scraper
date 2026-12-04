"""Offline tests for the DraftKings transport: how a call is written and how an answer is classified.

    python -m pytest draftkings/test_fetch.py -q
"""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config  # noqa: E402
from draftkings import fetch  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def text_of(name):
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as f:
        return f.read()


class Response:
    def __init__(self, status, text, content_type="application/json"):
        self.status_code, self.text, self.headers = status, text, {"content-type": content_type}

    def json(self):
        return json.loads(self.text)


class Session:
    """Answers each get() with the next queued response and records the calls."""

    def __init__(self, *responses):
        self.responses, self.calls = list(responses), []

    def get(self, url, headers=None, timeout=None):
        self.calls.append((url, headers))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


@pytest.fixture
def session(monkeypatch):
    def install(*responses):
        sess = Session(*responses)
        monkeypatch.setattr(fetch, "_session", lambda: sess)
        monkeypatch.setattr(fetch, "_drop_session", lambda: sess.calls.append(("dropped", None)))
        return sess
    monkeypatch.setattr(config, "RETRY_BACKOFF", 0)
    monkeypatch.setattr(config, "DRAFTKINGS_SITE", "US-NJ-SB")
    return install


def test_site_names():
    assert fetch._site_key() == "dkusnj"
    assert fetch._location() == "US-NJ"


def test_query_is_encoded_as_the_pages_encode_it():
    assert fetch._query((("eventsQuery", "$filter=id in ('34118094')"), ("isBatchable", "true"))) == \
        "eventsQuery=%24filter%3Did%20in%20%28%2734118094%27%29&isBatchable=true"


def test_league_subcategory_call_is_the_league_pages_own(session):
    sess = session(Response(200, text_of("league_nba_subcategory_with_shares.json")))
    fetch.fetch_league_subcategory("42648", "4511")
    url, headers = sess.calls[0]
    assert url == (
        "https://sportsbook-nash.draftkings.com/sites/US-NJ-SB/api/sportscontent/controldata/league/leagueSubcategory"
        "/v1/markets?isBatchable=false&templateVars=42648&eventsQuery=%24filter%3DleagueId%20eq%20%2742648%27%20AND%20"
        "clientMetadata%2FSubcategories%2Fany%28s%3A%20s%2FId%20eq%20%274511%27%29&marketsQuery=%24filter%3D"
        "clientMetadata%2FsubCategoryId%20eq%20%274511%27%20AND%20tags%2Fall%28t%3A%20t%20ne%20%27SportcastBetBuilder"
        "%27%29&include=Events%2CMarketSplits&entity=events")
    assert headers["x-client-feature"] == "leagueSubcategory" and headers["x-client-page"] == "league"
    assert headers["x-pe-loc"] == "US-NJ" and headers["x-pe-ep"] == "SB"
    assert headers["origin"] == "https://sportsbook.draftkings.com"
    assert "user-agent" not in headers and "accept-language" not in headers     # the session's own


def test_event_subcategory_and_main_lines_calls(session):
    sess = session(Response(200, text_of("event_subcategory_with_shares.json")),
                   Response(200, text_of("events_main_lines.json")))
    fetch.fetch_event_subcategory("35102241", "4511")
    fetch.fetch_main_lines(["35102241", "35102503"])
    assert "/controldata/event/eventSubcategory/v1/markets?isBatchable=false&templateVars=35102241&marketsQuery=" \
           "%24filter%3DeventId%20eq%20%2735102241%27%20AND%20clientMetadata%2FsubCategoryId%20eq%20%274511%27" in sess.calls[0][0]
    assert sess.calls[0][0].endswith("&include=MarketSplits&entity=markets")
    assert "eventsQuery=%24filter%3Did%20in%20%28%2735102241%27%2C%2735102503%27%29&marketsQuery=%24filter%3Dtags%2F" \
           "any%28t%3A%20t%20eq%20%27PrimaryMarket%27%29" in sess.calls[1][0]
    assert sess.calls[1][1]["x-client-feature"] == "primaryMarkets"


def test_board_paths_name_the_site_by_its_key(session):
    sess = session(Response(200, text_of("league_nba_board.json")), Response(200, text_of("event_menu.json")),
                   Response(200, text_of("sports_menu.json")), Response(200, text_of("live_sport_basketball.json")))
    fetch.fetch_league("42648", "487", "4511")
    fetch.fetch_event_menu("35102241")
    fetch.fetch_sports()
    fetch.fetch_live_sport("2")
    host = "https://sportsbook-nash.draftkings.com/api/sportscontent"
    assert [url for url, _ in sess.calls] == [
        host + "/dkusnj/v1/leagues/42648/categories/487/subcategories/4511",
        host + "/dkusnj/v1/events/35102241/categories/0",
        host + "/navigation/dkusnj/v3/nav/sports",
        host + "/views/dkusnj/v1/sports/2/live",
    ]


def test_tracing_ids_are_new_on_every_call():
    first, second = fetch._headers("menu"), fetch._headers("menu")
    assert first["traceparent"] != second["traceparent"]
    assert first["traceparent"].startswith("00-") and first["traceparent"].endswith("-01")
    assert first["x-datadog-trace-id"].isdigit()


def test_not_found_is_the_sites_json_error(session):
    session(Response(404, text_of("league_not_found.json")))
    with pytest.raises(fetch.DraftkingsNotFound, match="league 999999999 not found"):
        fetch.fetch_league("999999999")


def test_event_answer_without_an_event_is_not_found(session):
    session(Response(200, json.dumps({"events": []})))
    with pytest.raises(fetch.DraftkingsNotFound):
        fetch.fetch_event("999999999")


def test_refused_call_shape_is_a_bad_request_and_not_retried(session):
    sess = session(Response(400, json.dumps({"errorStatus": {"code": "MRKTBFF-400"}})))
    with pytest.raises(fetch.DraftkingsBadRequest, match="MRKTBFF-400"):
        fetch.fetch_event_subcategory("35102241", "4511")
    assert len(sess.calls) == 1


def test_access_denied_is_blocked_and_retried_on_a_fresh_session(session):
    denied = Response(403, text_of("blocked_access_denied.html"), "text/html")
    sess = session(*[denied] * config.MAX_RETRIES)
    with pytest.raises(fetch.DraftkingsBlocked):
        fetch.fetch_sports()
    assert [url for url, _ in sess.calls].count("dropped") == config.MAX_RETRIES


def test_block_then_answer_passes(session):
    sess = session(Response(403, "<HTML>Access Denied</HTML>", "text/html"), Response(200, text_of("sports_menu.json")))
    assert len(fetch.fetch_sports()["sports"]) == 24
    assert len(sess.calls) == 3      # the refused try, the dropped session, the answer


def test_html_where_json_was_expected_is_blocked(session):
    session(*[Response(200, "<html>challenge</html>", "text/html")] * config.MAX_RETRIES)
    with pytest.raises(fetch.DraftkingsBlocked):
        fetch.fetch_trending()


def test_edge_404_and_5xx_are_upstream_errors(session):
    session(*[Response(404, "<html>404</html>", "text/html")] * config.MAX_RETRIES)
    with pytest.raises(fetch.DraftkingsUpstreamError):
        fetch.fetch_sports()
    session(*[Response(502, "bad gateway", "text/plain")] * config.MAX_RETRIES)
    with pytest.raises(fetch.DraftkingsUpstreamError):
        fetch.fetch_sports()


def test_transport_failure_is_retried(session):
    sess = session(ConnectionError("reset"), Response(200, text_of("search_trending.json")))
    assert fetch.fetch_trending()["recommendations"]
    assert ("dropped", None) in sess.calls


def test_search_in_a_sport_the_text_finds_nothing_in(session):
    sess = session(Response(410, ""))
    assert fetch.fetch_search("lakers", "7") is None
    assert sess.calls[0][0].endswith("/api/search/v5/search?searchText=lakers&tabId=7&resultType=Sportsbook")


def test_prices_take_at_most_five_selections(session):
    sess = session(Response(200, text_of("history_prices_week.json")))
    fetch.fetch_history_prices([f"s{n}" for n in range(8)], "1W")
    assert "selectionIds=s0%2Cs1%2Cs2%2Cs3%2Cs4&window=1W&projection=slim" in sess.calls[0][0]
