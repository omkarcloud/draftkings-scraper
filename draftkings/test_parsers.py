"""Offline tests for the DraftKings parsers, reference resolvers and value helpers.

    python -m pytest draftkings/test_parsers.py -q
"""
import gzip
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from draftkings import parsers, refs  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def fx(name):
    path = os.path.join(FIXTURES, name)
    with (gzip.open(path, "rt", encoding="utf-8") if name.endswith(".gz") else open(path, encoding="utf-8")) as f:
        return json.load(f)


# ---- values --------------------------------------------------------------------------

@pytest.mark.parametrize("text, value", [
    ("−105", -105), ("-115", -115), ("+361", 361), ("+1,300", 1300), ("EVEN", 100),
    ("", None), (None, None), ("n/a", None),
])
def test_american(text, value):
    assert parsers.american(text) == value


@pytest.mark.parametrize("text, value", [("51%", 51), ("92.8%", 92.8), ("7.0%", 7), ("51", None), (None, None)])
def test_percent(text, value):
    assert parsers.percent(text) == value


@pytest.mark.parametrize("text, value", [
    ("NOT_STARTED", "not_started"), ("TwoTeam", "two_team"), ("Home", "home"), ("AwayPlayer", "away_player"),
    (None, None), ("", None),
])
def test_lower_snake(text, value):
    assert parsers.lower_snake(text) == value


def test_score_keeps_a_tennis_advantage_as_text():
    assert parsers.score("59") == 59
    assert parsers.score("A") == "A"
    assert parsers.score(None) is None


def test_country_keeps_namibia_and_drops_the_unknown_code():
    assert parsers.country("NA") == "NA"
    assert parsers.country("ZZ") is None and parsers.country("") is None and parsers.country(None) is None


def test_odds_are_numbers():
    assert parsers.odds({"american": "−105", "decimal": "1.95", "fractional": "20/21", "percentage": "51%",
                         "multiplier": "1.95x"}) == \
        {"american": -105, "decimal": 1.95, "fractional": "20/21", "implied_probability": 51}
    assert parsers.odds(None) == {"american": None, "decimal": None, "fractional": None, "implied_probability": None}


# ---- the menus -----------------------------------------------------------------------

def test_sports_menu():
    menu = parsers.parse_sports(fx("sports_menu.json"))
    assert len(menu["sports"]) == 24
    basketball = next(s for s in menu["sports"] if s["id"] == "2")
    assert basketball == {"id": "2", "name": "Basketball", "slug": "basketball",
                          "link": "https://sportsbook.draftkings.com/sports/basketball", "leagues_count": 39}
    nba = next(l for l in menu["featured_leagues"] if l["id"] == "42648")
    assert nba["slug"] == "nba"
    assert nba["link"] == "https://sportsbook.draftkings.com/leagues/basketball/nba"
    assert nba["sport"] == {"id": "2", "name": "Basketball"}
    assert nba["is_featured"] is True
    assert all(l["link"] for l in menu["featured_leagues"])


def test_sport_leagues():
    found = parsers.parse_sport_leagues(fx("sport_basketball_leagues.json"))
    assert found["sport"]["name"] == "Basketball"
    assert found["sport"]["leagues_count"] == len(found["leagues"]) == 39
    assert {l["sport"]["id"] for l in found["leagues"]} == {"2"}
    assert all(l["id"] and l["name"] and l["slug"] for l in found["leagues"])


def test_league_details_and_menu():
    league = parsers.parse_league_details(fx("league_nba_board.json"))
    assert league["id"] == "42648" and league["name"] == "NBA"
    assert league["sport"]["slug"] == "basketball"
    assert league["regions"] == ["United States"]
    assert league["events_count"] == 4
    game_lines = league["categories"][0]
    assert (game_lines["id"], game_lines["name"]) == ("487", "Game Lines")
    assert {"id": "4511", "name": "Game"} in game_lines["subcategories"]
    assert sum(len(c["subcategories"]) for c in league["categories"]) == 111


def test_league_details_of_an_answer_without_a_league():
    assert parsers.parse_league_details(fx("league_not_found.json")) is None
    assert parsers.parse_league_details({}) is None


# ---- boards --------------------------------------------------------------------------

def test_league_board_joins_markets_and_selections():
    events = parsers.board(fx("league_nba_board.json"))
    assert len(events) == 4
    event = events[0]
    assert event["id"] == "35102241"
    assert event["name"] == "PHI 76ers @ ATL Hawks"
    assert event["link"] == "https://sportsbook.draftkings.com/event/phi-76ers-%40-atl-hawks/35102241"
    assert event["start_time"] == "2026-12-05T00:10:00Z"
    assert (event["status"], event["is_live"], event["participant_type"]) == ("not_started", False, "two_team")
    assert event["sport"] == {"id": "2", "name": "Basketball"}
    assert event["league"] == {"id": "42648", "name": "NBA"}
    assert [(t["name"], t["role"], t["short_name"], t["rotation_number"]) for t in event["teams"]] == \
        [("PHI 76ers", "away", "PHI", 300), ("ATL Hawks", "home", "ATL", 301)]
    assert event["teams"][1]["colors"] == ["#C8102E", "#FDB927", "#000000"]
    assert (event["score"], event["period"]) == (None, None)
    assert (event["number_of_parts"], event["seconds_per_part"]) == (4, 720)
    assert [m["name"] for m in event["markets"]] == ["Moneyline", "Spread", "Total"]
    spread = event["markets"][1]
    assert spread["subcategory"] == {"id": "4511", "name": "Game"}
    assert spread["type"]["name"] == "Spread"
    first = spread["selections"][0]
    assert isinstance(first["odds"]["american"], int) and isinstance(first["odds"]["decimal"], float)
    assert isinstance(first["line"], float) and first["outcome_type"] in ("home", "away")
    assert first["bet_percent"] is None and first["handle_percent"] is None      # this call carries no shares
    assert all(len(m["selections"]) == 2 for e in events for m in e["markets"])


def test_subcategory_board_carries_the_shares():
    events = parsers.board(fx("league_nba_subcategory_with_shares.json"), {"4511": "Game"})
    selection = events[0]["markets"][0]["selections"][0]
    assert selection["label"] == "PHI 76ers"
    assert (selection["bet_percent"], selection["handle_percent"]) == (81, 83)
    assert selection["true_odds"] == 1.85470086
    assert events[0]["markets"][0]["subcategory"] == {"id": "4511", "name": "Game"}
    assert events[0]["media"]           # this call names the stats and stream providers


def test_unshown_values_can_be_left_out():
    events = parsers.board(fx("league_nba_subcategory_with_shares.json"), show_unshown=False)
    selection = events[0]["markets"][0]["selections"][0]
    assert selection["true_odds"] is None and selection["handle_percent"] is None
    assert selection["bet_percent"] == 81


def test_board_of_a_subcategory_the_league_does_not_have_is_empty():
    assert parsers.board(fx("league_nba_unknown_subcategory.json")) == []
    assert parsers.board(fx("events_main_lines_none.json")) == []
    assert parsers.board({}) == []


def test_live_event_of_a_board_has_period_and_score():
    events = parsers.board(fx("league_tennis_live.json"))
    live = next(e for e in events if e["is_live"])
    assert live["status"] == "started" and live["period"] == "1st"
    assert live["score"] == {"first_team_score": 30, "second_team_score": 0, "team_on_serve": 1,
                             "periods": [{"name": "1", "first_team_score": 1, "second_team_score": 3}]}
    assert [t["id"] for t in live["teams"]] == [None, None]            # a tennis player has no id here
    assert [t["role"] for t in live["teams"]] == ["home", "away"]


# the eventScore of a started tennis game as the live page's own controldata call answered it (2026-12-03),
# where the page showed "Veronika Podrez 40 6 7 1 VS Weronika Falkowska 15 7 6 4"
EVENT_SCORE = {"gamePartScores": [{"homeScore": "6", "awayScore": "7", "name": "1"},
                                  {"homeScore": "7", "awayScore": "6", "name": "2"},
                                  {"homeScore": "1", "awayScore": "4", "name": "3"}],
               "currentGamePartScore": {"homeScore": "40", "awayScore": "15"}, "metadata": {"onServe": "away"}}


def test_started_event_of_a_pages_call_has_its_score():
    raw = fx("league_tennis_live.json")
    started = next(e for e in raw["events"] if e["status"] == "STARTED")
    del started["eventScorecard"]           # the pages' own calls carry eventScore instead
    started["eventScore"] = EVENT_SCORE
    live = next(e for e in parsers.board(raw) if e["is_live"])
    assert [t["role"] for t in live["teams"]] == ["home", "away"]
    assert live["score"] == {"first_team_score": 40, "second_team_score": 15, "team_on_serve": 2,
                             "periods": [{"name": "1", "first_team_score": 6, "second_team_score": 7},
                                         {"name": "2", "first_team_score": 7, "second_team_score": 6},
                                         {"name": "3", "first_team_score": 1, "second_team_score": 4}]}


def test_event_score_of_a_league_that_lists_the_away_team_first():
    raw = fx("league_nba_subcategory_with_shares.json")
    assert raw["leagues"][0]["isTeamSwap"] is True
    raw["events"][0]["eventScore"] = {"mainScore": {"homeScore": "89", "awayScore": "81"},
                                      "gamePartScores": [{"homeScore": "24", "awayScore": "19", "name": "Q1"}],
                                      "metadata": {"inPossession": "home"}}
    event = parsers.board(raw)[0]
    assert [t["role"] for t in event["teams"]] == ["away", "home"]
    assert event["score"] == {"first_team_score": 81, "second_team_score": 89, "team_on_serve": 2,
                              "periods": [{"name": "Q1", "first_team_score": 19, "second_team_score": 24},
                                          {"name": "T", "first_team_score": 81, "second_team_score": 89}]}
    assert parsers.board(raw)[1]["score"] is None           # a game that has not started has no eventScore


def test_event_score_without_a_score_is_none():
    assert parsers._scorecard(None, "6", False) is None
    assert parsers._scorecard({"gamePartScores": [], "currentGamePartScore": {"homeScore": "", "awayScore": ""}}, "6", False) is None


def test_outright_event_has_many_participants_and_no_line():
    event = parsers.board(fx("league_golf_outright.json"))[0]
    assert event["participant_type"] == "multi_team"
    assert event["id"] == "1d95a436-71f5-4731-f9aa-08df43ed8d20"
    assert event["settlement_time"] == "2026-12-06T23:00:00Z"
    assert len(event["teams"]) == 20
    winner = event["markets"][0]
    assert winner["name"] == "Outright Winner"
    assert len(winner["selections"]) > 10
    assert all(s["line"] is None and s["outcome_type"] is None for s in winner["selections"])


def test_player_prop_selection_names_the_player_and_the_line():
    events = parsers.board(fx("league_nba_player_points.json.gz"))
    market = events[0]["markets"][0]
    assert market["name"] == "Giannis Antetokounmpo Points O/U"
    over = market["selections"][0]
    assert (over["label"], over["line"], over["outcome_type"]) == ("Over", 29.5, "over")
    player = over["participants"][0]
    assert (player["id"], player["name"], player["type"]) == ("33178", "Giannis Antetokounmpo", "player")
    assert (player["stat_name"], player["stat_value"]) == ("PPG", 28.4)


def test_three_way_market_has_a_tie():
    events = parsers.board(fx("league_epl_three_way.json.gz"))
    moneyline = events[0]["markets"][0]
    assert len(moneyline["selections"]) == 3
    assert [s["outcome_type"] for s in moneyline["selections"]] == ["home", "tie", "away"]


def test_event_popular_markets_name_their_subcategories():
    event = parsers.board(fx("event_popular_markets.json.gz"))[0]
    assert len(event["markets"]) == 136
    assert all(m["subcategory"]["name"] for m in event["markets"])
    correct_score = next(m for m in event["markets"] if m["name"] == "Correct Score")
    assert {(s["score_home"], s["score_away"]) for s in correct_score["selections"]} >= {(118, 103)}
    milestones = [s["milestone"] for m in event["markets"] for s in m["selections"] if s["milestone"] is not None]
    assert milestones and all(isinstance(v, (int, float)) for v in milestones)


def test_event_category_board():
    event = parsers.board(fx("event_category_game_lines.json"))[0]
    assert event["id"] == "35102241"
    assert len(event["markets"]) == 5
    assert {m["subcategory"]["name"] for m in event["markets"]} >= {"Game"}


def test_event_subcategory_markets_have_no_event_record():
    markets = parsers.parse_markets(fx("event_subcategory_with_shares.json"), {"4511": "Game"})
    assert [event_id for event_id, _ in markets] == ["35102241"] * 3
    assert [m["name"] for _, m in markets] == ["Moneyline", "Spread", "Total"]
    assert all(s["bet_percent"] is not None for _, m in markets for s in m["selections"])


def test_main_lines_of_many_events():
    events = parsers.board(fx("events_main_lines.json"))
    assert [e["id"] for e in events] == ["35102241", "35102503"]         # the unknown third id is left out
    assert all(len(e["markets"]) == 3 for e in events)
    assert events[0]["markets"][0]["selections"][0]["bet_percent"] is not None


# ---- one event -----------------------------------------------------------------------

def test_event_details_with_its_menu():
    event = parsers.parse_event_details(fx("event_record.json"), fx("event_menu.json"))
    assert event["id"] == "35102241" and "markets" not in event
    assert event["link"].endswith("/event/phi-76ers-%40-atl-hawks/35102241")
    assert event["media"] and event["tags"]
    assert event["categories"][0]["name"] and event["categories"][0]["subcategories"]
    assert parsers.event_menu(fx("event_menu.json")) == event["categories"]


def test_event_details_without_a_menu():
    event = parsers.parse_event_details(fx("event_record.json"))
    assert event["categories"] is None


def test_outright_event_details_link_uses_the_site_slug():
    event = parsers.parse_event_details(fx("event_record_outright.json"))
    assert event["participant_type"] == "multi_team"
    assert event["link"] == "https://sportsbook.draftkings.com/event/nba-2026-27/442156d5-fdc4-45d1-d165-08deb4d6d015"


def test_event_details_of_an_error_answer():
    assert parsers.parse_event_details(fx("event_not_found.json")) is None


# ---- live ----------------------------------------------------------------------------

def test_live_sports():
    sports, total, first = parsers.parse_live_sports(fx("live_sports.json"))
    assert sports[0] == {"id": "6", "name": "Tennis"}
    assert len(sports) == 7 and isinstance(total, int)
    assert first and all(e["sport"] == sports[0] for e in first)
    assert parsers.parse_live_sports({}) == ([], None, [])


def test_live_sport_events_carry_clock_score_and_offers():
    events = parsers.parse_live_sport(fx("live_sport_basketball.json"))
    assert len(events) == 1
    event = events[0]
    assert (event["status"], event["is_live"]) == ("started", True)
    assert event["sport"] == {"id": "2", "name": "Basketball"}
    assert event["league"]["name"] and event["period"]
    assert set(event["clock"]) == {"minute", "second", "is_running"}
    assert isinstance(event["score"]["first_team_score"], int)
    assert len(event["teams"]) == 2 and event["teams"][0]["name"]
    spread = next(m for m in event["markets"] if m["name"] == "Spread")
    assert spread["subcategory"] == {"id": "4511", "name": "Game"}
    assert [s["line"] for s in spread["selections"]] == [-7.5, 7.5]
    assert spread["selections"][0]["odds"] == {"american": -115, "decimal": 1.86, "fractional": "20/23"}
    assert all(s["id"] for m in event["markets"] for s in m["selections"])       # hidden outcomes are left out


def test_live_view_names_every_league_with_a_game_on():
    group = fx("live_sport_tennis.json")["featuredDisplayGroup"]
    leagues = parsers.parse_live_leagues(group)
    assert len(leagues) == 8 and leagues[0] == {"id": "90371", "name": "M15 Heraklion"}
    clocks = parsers.live_clocks(group)
    assert len(clocks) == 3 and all(set(c) == {"minute", "second", "is_running"} for c in clocks.values())
    assert parsers.parse_live_leagues(None) == [] and parsers.live_clocks(None) == {}


def test_live_tennis_names_who_serves():
    events = parsers.parse_live_sport(fx("live_sport_tennis.json"))
    assert len(events) == 3
    assert all(e["score"]["team_on_serve"] in (1, 2) for e in events)
    assert parsers.parse_live_sport({}) == []


# ---- search --------------------------------------------------------------------------

def test_search():
    found = parsers.parse_search(fx("search_lakers.json.gz"))
    assert found["sports"] == [{"id": "2", "name": "Basketball"}, {"id": "8", "name": "Hockey"}]
    lakers = found["matches"][0]
    assert (lakers["id"], lakers["type"], lakers["name"], lakers["abbreviation"]) == ("32927", "team", "LAL Lakers", "LAL")
    assert lakers["image"].startswith("https://")
    assert len(found["events"]) == 5
    assert sum(len(e["markets"]) for e in found["events"]) == 8


def test_search_with_no_result_keeps_the_fuzzy_match_and_no_event():
    found = parsers.parse_search(fx("search_no_result.json"))
    assert found["events"] == [] and found["sports"] == []
    assert [m["type"] for m in found["matches"]] == ["player"]
    assert parsers.parse_search(None) == {"sports": [], "matches": [], "events": []}


def test_suggestions_and_trending():
    suggestions = parsers.parse_suggestions(fx("search_suggestions.json"))
    assert suggestions[0] == "Lakers" and len(suggestions) == 6 and "lak" not in suggestions
    assert parsers.parse_suggestions(fx("search_suggestions_none.json")) == []      # the site echoes the text
    assert len(parsers.parse_trending(fx("search_trending.json"))) == 5


# ---- parlays -------------------------------------------------------------------------

def test_parlays():
    parlays = parsers.parse_parlays(fx("event_parlays.json"))
    assert len(parlays) == 10
    first = parlays[0]
    assert first["title"] and first["legs"] and first["image"].startswith("https://")
    assert isinstance(first["odds"]["american"], int) and isinstance(first["bet_count"], int)
    assert first["end_time"].endswith("Z")
    assert all(leg["selection_id"] and leg["label"] and leg["market_id"] for p in parlays for leg in p["legs"])
    # the event page lists them as the answer does, from the highest sortOrder down
    assert [p["id"] for p in parlays] == [card["id"] for card in fx("event_parlays.json")["contentCards"]]
    assert (first["title"], first["tags"]) == ("Points Parade", ["priority-1", "OSB"])
    assert parsers.parse_parlays(fx("event_parlays_none.json")) == []


# ---- price history -------------------------------------------------------------------

def test_history_market():
    found = parsers.parse_history_market(fx("history_market.json"))
    assert found["market"] == {"id": "1_87504101", "name": "Moneyline", "is_suspended": False}
    assert found["event"]["id"] == "35122501" and found["event"]["league"]["name"] == "NBA"
    assert (found["windows"], found["default_window"]) == (["1D", "1W"], "1W")
    assert [(s["id"], s["label"], s["odds"]["american"], s["probability"]) for s in found["selections"]] == \
        [("0ML87504101_3", "WAS Wizards", 361, 21), ("0ML87504101_1", "MIA Heat", -468, 79)]


def test_market_the_site_keeps_no_history_for():
    assert parsers.parse_history_market(fx("history_market_without_history.json")) is None
    assert parsers.parse_history_market(fx("history_market_not_found.json")) is None


def test_history_points_are_oldest_first():
    raw = fx("history_prices_week.json")
    points = parsers.parse_history_points(raw, "0ML87504101_3")
    assert len(points) == 7
    assert [p["time"] for p in points] == sorted(p["time"] for p in points)
    assert points[-1] == {"time": "2026-12-03T12:45:00Z", "probability": 21,
                          "odds": {"american": 361, "decimal": 4.61, "fractional": "361/100", "implied_probability": 21}}
    assert parsers.parse_history_points(raw, "unknown") == []
    assert parsers.history_frame(raw) == {"granularity": "1hour", "window_start": "2026-11-26T12:00:00Z",
                                          "window_end": "2026-12-03T12:00:00Z"}


# ---- refs ----------------------------------------------------------------------------

@pytest.mark.parametrize("value, resolved", [
    ("2", "2"), ("Basketball", "basketball"), ("Aussie Rules", "aussierules"),
    ("https://sportsbook.draftkings.com/sports/basketball", "basketball"),
    ("sportsbook.draftkings.com/leagues/basketball/nba", "basketball"),
])
def test_resolve_sport(value, resolved):
    assert refs.resolve_sport(value) == resolved


@pytest.mark.parametrize("value, resolved", [
    ("42648", "42648"), ("NBA", "nba"), ("basketball/nba", "basketball/nba"),
    ("germany---1.bundesliga", "germany---1.bundesliga"),           # a slug as the site writes it, with a dot
    ("https://sportsbook.draftkings.com/leagues/basketball/nba?category=game-lines", "basketball/nba"),
    ("https://sportsbook.draftkings.com/leagues/soccer/argentina---liga-profesional", "soccer/argentina---liga-profesional"),
])
def test_resolve_league(value, resolved):
    assert refs.resolve_league(value) == resolved


@pytest.mark.parametrize("value, resolved", [
    ("35122501", "35122501"),
    ("https://sportsbook.draftkings.com/event/was-wizards-%40-mia-heat/35122501", "35122501"),
    ("442156D5-fdc4-45d1-d165-08deb4d6d015", "442156d5-fdc4-45d1-d165-08deb4d6d015"),
    ("https://sportsbook.draftkings.com/event/nba-2026-27/442156d5-fdc4-45d1-d165-08deb4d6d015?x=1",
     "442156d5-fdc4-45d1-d165-08deb4d6d015"),
])
def test_resolve_event(value, resolved):
    assert refs.resolve_event(value) == resolved


@pytest.mark.parametrize("resolver, value", [
    (refs.resolve_sport, "!!!"), (refs.resolve_sport, "https://example.com/sports/basketball"),
    (refs.resolve_sport, "https://sportsbook.draftkings.com/event/x/1"),
    (refs.resolve_league, "!!"), (refs.resolve_league, "https://sportsbook.draftkings.com/sports/basketball"),
    (refs.resolve_event, "abc"), (refs.resolve_event, "https://sportsbook.draftkings.com/leagues/basketball/nba"),
    (refs.resolve_events, ""), (refs.resolve_events, "1,abc"), (refs.resolve_market, "1 87504101"),
    (refs.resolve_group, "//"),
])
def test_resolvers_reject(resolver, value):
    with pytest.raises(ValueError):
        resolver(value)


def test_resolve_events_dedupes_and_caps():
    assert refs.resolve_events("1, 2,1 ,https://sportsbook.draftkings.com/event/x/3") == ["1", "2", "3"]
    with pytest.raises(ValueError):
        refs.resolve_events(",".join(str(n) for n in range(1, refs.MAX_BULK_EVENTS + 2)))


def test_resolve_group_and_slug():
    assert refs.resolve_group("487") == "487"
    assert refs.resolve_group("Game Lines") == "game-lines"
    assert refs.slug("Points O/U") == "points-o-u"


def test_event_link():
    assert refs.event_link("WAS Wizards @ MIA Heat", "35122501") == \
        "https://sportsbook.draftkings.com/event/was-wizards-%40-mia-heat/35122501"
    assert refs.event_link("NBA 2026/27", "g", "nba-2026-27") == "https://sportsbook.draftkings.com/event/nba-2026-27/g"
    assert refs.event_link("NBA 2026/27", "g", "NBA 2026/27") == "https://sportsbook.draftkings.com/event/nba-2026-27/g"
    assert refs.event_link("x", None) is None


def test_futures_market_offers_every_window():
    found = parsers.parse_history_market(fx("history_market_futures.json.gz"))
    assert (found["windows"], found["default_window"]) == (["1D", "1W", "1M", "ALL"], "ALL")
    assert len(found["selections"]) == 55 and found["selections"][0]["label"] == "Spain"
    assert found["event"]["name"] == "World Cup 2030"


def test_history_points_of_every_window():
    year = parsers.parse_history_points(fx("history_prices_all_two_teams.json"),
                                             "0QA352820195#2217740914_4L217878Q13687Q2-1")
    assert len(year) == 33 and all(p["time"].endswith("Z") for p in year)
    assert parsers.history_frame(fx("history_prices_all_two_teams.json"))["granularity"] == "daily"
    month = parsers.parse_history_points(fx("history_prices_game_month.json"), "0ML87454410_3")
    assert len(month) == 17 and parsers.history_frame(fx("history_prices_game_month.json"))["granularity"] == "6hour"


def test_parlays_shared_by_two_games_have_legs_in_both():
    first = {p["id"]: p for p in parsers.parse_parlays(fx("league_parlays_game_76ers_hawks.json"))}
    second = {p["id"]: p for p in parsers.parse_parlays(fx("league_parlays_game_spurs_mavericks.json"))}
    shared = set(first) & set(second)
    assert len(first) == 10 and len(second) == 9 and len(shared) == 6
    assert all({leg["event_id"] for leg in first[i]["legs"]} == {"35102241", "35102503"} for i in shared)


def test_is_main_is_the_sites_flag_or_none():
    board = parsers.board(fx("league_nba_board.json"))
    assert {s["is_main"] for e in board for m in e["markets"] for s in m["selections"]} == {True}
    shares = parsers.board(fx("league_nba_subcategory_with_shares.json"))      # the page's own call has no `main`
    assert {s["is_main"] for e in shares for m in e["markets"] for s in m["selections"]} == {None}
    assert {m["is_main"] for e in shares for m in e["markets"]} == {None}
    assert parsers.flag(False) is False and parsers.flag("true") is None
