"""Offline tests for the /draftkings/* endpoint functions: which call serves an
answer, the fallbacks, and what a name the site does not have becomes.

    python -m pytest draftkings/test_api.py -q
"""
import gzip
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from draftkings import api  # noqa: E402
from draftkings.fetch import DraftkingsBadRequest, DraftkingsNotFound  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def fx(name):
    path = os.path.join(FIXTURES, name)
    with (gzip.open(path, "rt", encoding="utf-8") if name.endswith(".gz") else open(path, encoding="utf-8")) as f:
        return json.load(f)


@pytest.fixture
def site(monkeypatch):
    """The fetch layer answered from fixtures, the cache switched off; `calls` records what was asked."""
    calls = []

    def answer(name, fixture):
        def fake(*args):
            calls.append((name, *args))
            if isinstance(fixture, Exception):
                raise fixture
            return fx(fixture) if isinstance(fixture, str) else fixture
        monkeypatch.setattr(api, name, fake)
    monkeypatch.setattr(api, "cached_call", lambda namespace, data, fn, ttl: fn(**data))
    answer("fetch_sports", "sports_menu.json")
    answer("fetch_sport_leagues", "sport_basketball_leagues.json")
    answer("fetch_league", "league_nba_board.json")
    answer("fetch_league_subcategory", "league_nba_subcategory_with_shares.json")
    answer("fetch_event", "event_record.json")
    answer("fetch_event_menu", "event_menu.json")
    answer("fetch_event_markets", "event_category_game_lines.json")
    answer("fetch_event_subcategory", "event_subcategory_with_shares.json")
    answer("fetch_main_lines", "events_main_lines.json")
    answer("fetch_parlays", "event_parlays.json")
    answer("fetch_live_sports", "live_sports.json")
    answer("fetch_live_sport", "live_sport_tennis.json")
    answer("fetch_search", "search_lakers.json.gz")
    answer("fetch_history_market", "history_market.json")
    answer("fetch_history_prices", "history_prices_week.json")
    return type("Site", (), {"calls": calls, "answer": staticmethod(answer)})


def names(calls):
    return [call[0] for call in calls]


def test_league_slug_and_link_become_an_id(site):
    assert api._league_id("42648") == "42648"
    assert api._league_id("nba") == "42648"                 # among the featured leagues
    assert api._league_id("basketball/nba") == "42648"      # a link: through the sport's leagues
    with pytest.raises(DraftkingsNotFound, match="pass its id or its link"):
        api._league_id("no-such-league")
    with pytest.raises(DraftkingsNotFound, match="sport 'curling' not found"):
        api._league_id("curling/nba")


def test_leagues_list(site):
    assert len(api.leagues_list()["leagues"]) == 39 and api.leagues_list()["sport"] is None
    assert api.leagues_list("basketball")["sport"]["id"] == "2"
    with pytest.raises(DraftkingsNotFound):
        api.leagues_list("curling")


def test_league_details_takes_its_slug_from_the_sports_menu(site):
    league = api.league_details("42648")
    assert (league["slug"], league["link"]) == ("nba", "https://sportsbook.draftkings.com/leagues/basketball/nba")
    assert league["categories"][0]["name"] == "Game Lines"


def test_events_list_main_lines_name_their_group(site):
    answer = api.events_list("42648")
    assert answer["league"]["id"] == "42648" and answer["league"]["sport"]["name"] == "Basketball"
    assert answer["category"] == {"id": "487", "name": "Game Lines"}
    assert answer["subcategory"] == {"id": "4511", "name": "Game"}
    assert len(answer["events"]) == 4
    assert "fetch_league_subcategory" not in names(site.calls)


def test_events_list_subcategory_uses_the_pages_call(site):
    answer = api.events_list("42648", subcategory="game")
    assert ("fetch_league_subcategory", "42648", "4511") in site.calls
    assert answer["category"]["name"] == "Game Lines"
    assert answer["events"][0]["markets"][0]["selections"][0]["bet_percent"] == 81
    assert answer["events"][0]["markets"][0]["subcategory"] == {"id": "4511", "name": "Game"}


def test_events_list_falls_back_to_the_board_when_the_pages_call_is_refused(site):
    site.answer("fetch_league_subcategory", DraftkingsBadRequest("MRKTBFF-400"))
    answer = api.events_list("42648", category="487", subcategory="4511")
    assert ("fetch_league", "42648", "487", "4511") in site.calls
    assert answer["events"][0]["markets"][0]["selections"][0]["bet_percent"] is None


def test_events_list_category_only_is_one_board_call(site):
    answer = api.events_list("42648", category="game-lines")
    assert ("fetch_league", "42648", "487") in site.calls
    # a league's category board is the markets of its first subcategory: the answer says which
    assert answer["category"] == {"id": "487", "name": "Game Lines"}
    assert answer["subcategory"] == {"id": "4511", "name": "Game"}


def test_events_list_category_keeps_what_was_asked_when_the_board_is_of_another_group(site):
    answer = api.events_list("42648", category="quick-hits")       # the fixture's markets are Game Lines / Game
    assert answer["category"] == {"id": "1157", "name": "Quick Hits"} and answer["subcategory"] is None


@pytest.mark.parametrize("params, word", [
    ({"category": "nope"}, "category"), ({"subcategory": "nope"}, "subcategory"),
    ({"category": "487", "subcategory": "15644"}, "subcategory"),       # a subcategory of another category
])
def test_events_list_rejects_a_group_the_league_does_not_have(site, params, word):
    with pytest.raises(ValueError, match=f"^{word}: "):
        api.events_list("42648", **params)


def test_event_details_survives_a_missing_menu(site):
    assert api.event_details("35102241")["categories"]
    site.answer("fetch_event_menu", DraftkingsBadRequest("refused"))
    details = api.event_details("35102241")
    assert details["id"] == "35102241" and details["categories"] is None


def test_event_markets_of_a_category(site):
    answer = api.event_markets("35102241", category="game-lines")
    assert ("fetch_event_markets", "35102241", "487") in site.calls
    assert answer["category"] == {"id": "487", "name": "Game Lines"} and answer["subcategory"] is None
    assert answer["id"] == "35102241" and len(answer["markets"]) == 5
    assert list(answer)[-1] == "markets"


def test_event_markets_of_a_subcategory_use_the_pages_call(site):
    answer = api.event_markets("35102241", subcategory="4511")
    assert ("fetch_event_subcategory", "35102241", "4511") in site.calls
    assert [m["name"] for m in answer["markets"]] == ["Moneyline", "Spread", "Total"]
    assert answer["markets"][0]["selections"][0]["handle_percent"] is not None
    assert answer["name"] == "PHI 76ers @ ATL Hawks"


def test_event_markets_subcategory_falls_back_to_its_category(site):
    site.answer("fetch_event_subcategory", DraftkingsBadRequest("MRKTBFF-400"))
    answer = api.event_markets("35102241", subcategory="4511")
    assert ("fetch_event_markets", "35102241", "487") in site.calls
    assert answer["markets"] and {m["subcategory"]["id"] for m in answer["markets"]} == {"4511"}


def test_event_markets_rejects_an_unknown_group(site):
    with pytest.raises(ValueError, match="^category: "):
        api.event_markets("35102241", category="nope")


def test_events_odds_lists_what_was_not_found(site):
    answer = api.events_odds(["35102503", "999999999", "35102241"])
    assert [e["id"] for e in answer["events"]] == ["35102503", "35102241"]       # in the order asked
    assert answer["not_found"] == ["999999999"]
    site.answer("fetch_main_lines", "events_main_lines_none.json")
    with pytest.raises(DraftkingsNotFound):
        api.events_odds(["999999999"])


def test_parlays_of_one_game_name_it(site):
    answer = api.event_parlays(event="35102241")
    assert [e["name"] for e in answer["events"]] == ["PHI 76ers @ ATL Hawks"] and len(answer["parlays"]) == 10
    assert set(answer["events"][0]) == {"id", "name", "link", "start_time", "status", "sport", "league"}


def test_parlays_of_a_league_read_its_next_games_and_keep_a_shared_parlay_once(site, monkeypatch):
    per_game = {"35102241": "league_parlays_game_76ers_hawks.json", "35102503": "league_parlays_game_spurs_mavericks.json"}

    def parlays_of(event_id):
        site.calls.append(("fetch_parlays", event_id))
        if event_id not in per_game:
            raise DraftkingsBadRequest("refused")           # a game whose call fails is left out
        return fx(per_game[event_id])
    monkeypatch.setattr(api, "fetch_parlays", parlays_of)
    answer = api.event_parlays(league="nba")
    asked = [call[1] for call in site.calls if call[0] == "fetch_parlays"]
    assert sorted(asked) == ["35102241", "35102243", "35102503", "35102693"]     # every game on the board
    assert [e["id"] for e in answer["events"]][:2] == ["35102241", "35102503"]    # soonest first
    assert len(answer["parlays"]) == 13                                            # 10 + 9, 6 of them shared
    assert len({p["id"] for p in answer["parlays"]}) == 13
    assert {leg["event_id"] for p in answer["parlays"] for leg in p["legs"]} >= {"35102241", "35102503"}


def test_parlays_of_a_league_without_games_are_empty(site):
    site.answer("fetch_league", "league_nba_unknown_subcategory.json")       # a board with no event
    assert api.event_parlays(league="42648") == {"events": [], "parlays": []}
    assert "fetch_parlays" not in names(site.calls)


def test_parlays_of_an_unknown_league_are_not_found(site):
    site.answer("fetch_league", DraftkingsNotFound("league 999999999 not found"))
    with pytest.raises(DraftkingsNotFound):
        api.event_parlays(league="999999999")


def test_live_reads_the_board_of_every_league_with_a_game_on(site):
    site.answer("fetch_league", "league_tennis_live.json")
    answer = api.events_live("tennis")
    leagues = [call[1] for call in site.calls if call[0] == "fetch_league"]
    assert len(leagues) == 8 and leagues[0] == "90371"            # the view names 8 tennis leagues
    assert answer["events"] and all(e["is_live"] and e["score"] for e in answer["events"])
    assert all(set(e["clock"]) == {"minute", "second", "is_running"} for e in answer["events"])
    assert answer["sports"] == [{"id": "6", "name": "Tennis", "events_count": len(answer["events"])}]
    assert answer["total_live_events"] == len(answer["events"])


def test_live_of_every_sport_asks_each_live_sport(site):
    site.answer("fetch_league", "league_tennis_live.json")
    answer = api.events_live()
    assert names(site.calls).count("fetch_live_sport") == 6        # 7 sports are live, the first came with the list
    assert [s["name"] for s in answer["sports"]][:2] == ["Tennis", "Basketball"]
    assert answer["total_live_events"] == 48                       # the site's own count


def test_live_leaves_out_a_league_whose_board_fails(site):
    site.answer("fetch_league", DraftkingsBadRequest("refused"))
    assert api.events_live("tennis")["events"] == []


def test_live_of_a_sport_without_a_game_is_empty(site):
    site.answer("fetch_live_sport", DraftkingsNotFound("no live games"))
    assert api.events_live("mma") == {"total_live_events": 0, "sports": [], "events": []}
    with pytest.raises(DraftkingsNotFound, match="sport 'curling' not found"):
        api.events_live("curling")


def test_search(site):
    answer = api.events_search("lakers", "basketball")
    assert ("fetch_search", "lakers", "2") in site.calls
    assert answer["query"] == "lakers" and len(answer["events"]) == 5
    site.answer("fetch_search", None)
    assert api.events_search("lakers", "baseball") == {"query": "lakers", "sports": [], "matches": [], "events": []}


def test_market_history(site):
    answer = api.market_history("1_87504101")
    assert ("fetch_history_prices", ["0ML87504101_3", "0ML87504101_1"], "1W") in site.calls
    assert (answer["window"], answer["granularity"]) == ("1w", "1hour")
    assert answer["available_windows"] == ["1d", "1w"]
    assert [len(s["points"]) for s in answer["selections"]] == [7, 7]
    assert list(answer)[-1] == "selections"


def test_market_without_history_is_not_found(site):
    site.answer("fetch_history_market", "history_market_without_history.json")
    with pytest.raises(DraftkingsNotFound, match="keeps no price history"):
        api.market_history("2_87454410")


def test_provider_ids_stay_out_unless_switched_on(site, monkeypatch):
    event = api.events_list("42648", subcategory="4511")["events"][0]
    assert event["media"] and all(set(medium) == {"provider", "type"} for medium in event["media"])
    assert "rotation_number" not in event["teams"][0]
    monkeypatch.setattr(api.config, "DRAFTKINGS_SHOW_PROVIDER_IDS", True)
    event = api.events_list("42648", subcategory="4511")["events"][0]
    assert event["media"][0]["id"] and event["teams"][0]["rotation_number"] == 300


def test_unshown_odds_follow_their_switch(site, monkeypatch):
    monkeypatch.setattr(api.config, "DRAFTKINGS_SHOW_UNSHOWN_ODDS", False)
    selection = api.events_list("42648", subcategory="4511")["events"][0]["markets"][0]["selections"][0]
    assert selection["true_odds"] is None and selection["handle_percent"] is None and selection["bet_percent"] == 81


def test_futures_history_defaults_to_everything_daily(site):
    site.answer("fetch_history_market", "history_market_futures.json.gz")
    site.answer("fetch_history_prices", "history_prices_all_two_teams.json")
    answer = api.market_history("352820195")
    asked = [call for call in site.calls if call[0] == "fetch_history_prices"]
    assert len(asked) == 11 and {call[2] for call in asked} == {"ALL"}          # 55 teams, 5 per call
    assert answer["available_windows"] == ["1d", "1w", "1m", "all"]
    assert (answer["window"], answer["granularity"]) == ("all", "daily")
    assert answer["window_start"] == "2025-12-04T00:00:00Z"
    spain = answer["selections"][0]
    assert spain["label"] == "Spain" and len(spain["points"]) == 33


def test_any_window_is_asked_also_one_the_chart_does_not_offer(site):
    site.answer("fetch_history_prices", "history_prices_game_month.json")
    answer = api.market_history("1_87504101", "1M")
    assert ("fetch_history_prices", ["0ML87504101_3", "0ML87504101_1"], "1M") in site.calls
    assert (answer["window"], answer["granularity"], answer["available_windows"]) == ("1m", "6hour", ["1d", "1w"])
