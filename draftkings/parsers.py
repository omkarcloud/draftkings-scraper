"""JSON -> clean dicts for every /draftkings/* endpoint. Pure functions, no I/O.

The fixtures in draftkings/fixtures/ are the site's raw answers, captured on
2026-12-03 and 2026-12-04 (the research's samples and this package's own
fetch.py).

One answer shape serves every board (a league, an event, the main lines of
many events, a search): flat lists `events`, `markets` and `selections`
that name each other by id, with `sports` and `leagues` beside them.
board() joins them into events that carry their markets, each market its
selections.

How the site writes a price: displayOdds holds texts, the American one with
a typographic minus ("−105", U+2212) on the boards and a plain one ("-115")
in the live views. Here a price is numbers: american -105, decimal 1.95,
implied_probability 51 (percent); the fraction stays text ("20/21").
"""
import re

from draftkings import refs
from scraper_utils.dates import iso_utc
from scraper_utils.text import clean
from scraper_utils.values import as_dict, as_list, g, number

MINUS = "−"


# ---- values --------------------------------------------------------------------------

def american(value):
    """'−105' / '-115' / '+361' -> -105 / -115 / 361; 'EVEN' -> 100; junk -> None."""
    text = str(value or "").strip().replace(MINUS, "-").replace(",", "")
    if text.upper() in ("EVEN", "EVS"):
        return 100
    return int(text) if re.fullmatch(r"[+-]?\d+", text) else None


def percent(value):
    """'51%' / '92.8%' -> 51 / 92.8; None for anything else."""
    text = str(value or "").strip()
    return number(text[:-1]) if text.endswith("%") else None


def lower_snake(value):
    """'NOT_STARTED' / 'TwoTeam' / 'Home' -> 'not_started' / 'two_team' / 'home'."""
    text = clean(value)
    if not text:
        return None
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", text).replace(" ", "_").lower()


def score(value):
    """A score as the site writes it ('59', '30', 'A' for advantage) -> a number where it is one."""
    text = clean(str(value)) if value is not None else None
    if text is None:
        return None
    parsed = number(text)
    return text if parsed is None else parsed


def flag(value):
    """A yes / no the site sends, as it sends it; None when it does not say. The
    league boards mark every price of their main lines `main: true`; an event's
    categories and the pages' own calls never send the key, which is not a no."""
    return value if isinstance(value, bool) else None


def country(value):
    """A participant's country as the site codes it ('US', 'NA' for Namibia, 'EN' for England);
    None for its "unknown" code ZZ."""
    text = clean(value)
    return None if not text or text.upper() == "ZZ" else text


def odds(display):
    """displayOdds -> {american, decimal, fractional, implied_probability}."""
    display = as_dict(display)
    return {
        "american": american(display.get("american")),
        "decimal": number(display.get("decimal")),
        "fractional": clean(display.get("fractional")),
        "implied_probability": percent(display.get("percentage")),
    }


def _id(value):
    return str(value) if value not in (None, "") else None


def _tags(value):
    return [str(t) for t in as_list(value) if t]


# ---- the menus -----------------------------------------------------------------------

def parse_sport(raw):
    slug = clean(raw.get("seoIdentifier"))
    slug = refs.compact(slug) if slug else None
    return {
        "id": _id(raw.get("id")),
        "name": clean(raw.get("name")),
        "slug": slug,
        "link": refs.sport_link(slug),
        "leagues_count": raw.get("leaguesCount") if isinstance(raw.get("leaguesCount"), int) else None,
    }


def parse_league(raw, sports_by_id=None):
    """A league of a menu answer (its `sport` filled from the answer's sports)."""
    sport = as_dict((sports_by_id or {}).get(_id(raw.get("sportId"))))
    slug = clean(raw.get("seoIdentifier"))
    tags = _tags(raw.get("tags"))
    return {
        "id": _id(raw.get("id")),
        "name": clean(raw.get("name")),
        "slug": slug.lower() if slug else None,
        "link": refs.league_link(sport.get("slug"), slug),
        "sport": {"id": _id(raw.get("sportId")), "name": sport.get("name")},
        "is_featured": "Featured" in tags or raw.get("featured") is True,
        "tags": tags,
    }


def parse_sports(raw):
    """The sports menu -> {sports, featured_leagues}."""
    sports = [parse_sport(s) for s in as_list(raw.get("sports")) if isinstance(s, dict)]
    by_id = {s["id"]: s for s in sports}
    return {
        "sports": sports,
        "featured_leagues": [parse_league(l, by_id) for l in as_list(raw.get("leagues")) if isinstance(l, dict)],
    }


def parse_sport_leagues(raw):
    """One sport's menu -> {sport, leagues}."""
    sports = [parse_sport(s) for s in as_list(raw.get("sports")) if isinstance(s, dict)]
    by_id = {s["id"]: s for s in sports}
    leagues = [parse_league(l, by_id) for l in as_list(raw.get("leagues")) if isinstance(l, dict)]
    sport = sports[0] if sports else None
    if sport:
        sport = {**sport, "leagues_count": len(leagues)}
    return {"sport": sport, "leagues": leagues}


def parse_menu(categories, subcategories):
    """A league's or an event's menu -> categories, each with its subcategories, in the site's order."""
    by_category = {}
    for sub in sorted((s for s in as_list(subcategories) if isinstance(s, dict)), key=lambda s: s.get("sortOrder") or 0):
        by_category.setdefault(_id(sub.get("categoryId")), []).append({
            "id": _id(sub.get("id")),
            "name": clean(sub.get("name")),
        })
    menu = []
    for category in sorted((c for c in as_list(categories) if isinstance(c, dict)), key=lambda c: c.get("sortOrder") or 0):
        menu.append({
            "id": _id(category.get("id")),
            "name": clean(category.get("name")),
            "subcategories": by_category.get(_id(category.get("id")), []),
        })
    return menu


# ---- a board -------------------------------------------------------------------------

def _team(raw):
    """A participant of an event."""
    meta = as_dict(raw.get("metadata"))
    return {
        "id": _id(raw.get("id")),
        "name": clean(raw.get("name")),
        "short_name": clean(meta.get("shortName")),
        "nickname": clean(meta.get("rosettaTeamName")),
        "role": lower_snake(raw.get("venueRole")),
        "type": lower_snake(raw.get("type")),
        "country_code": country(raw.get("countryCode")),
        "is_national_team": raw.get("isNationalTeam") if isinstance(raw.get("isNationalTeam"), bool) else None,
        "rotation_number": number(meta.get("retailRotNumber")),
        "ranking": number(meta.get("ranking")),
        "conference": clean(meta.get("conferenceName")),
        "colors": [c for c in (clean(meta.get(k)) for k in ("teamColor", "teamColorSecondary", "teamColorTertiary")) if c],
    }


def _scores(scorecard, event_score=None):
    """The score of a game that has started: the first and the second team
    are the event's `teams` in their order. None before the start."""
    scorecard = as_dict(scorecard)
    main = as_dict(scorecard.get("mainScorecard"))
    periods = []
    for card in as_list(scorecard.get("scorecards")) or as_list(scorecard.get("scoreCards")):
        if not isinstance(card, dict) or not clean(card.get("intervalName")):
            continue
        first, second = score(card.get("firstTeamScore")), score(card.get("secondTeamScore"))
        if first is None and second is None:
            continue        # a period that has not begun
        periods.append({"name": clean(card.get("intervalName")), "first_team_score": first, "second_team_score": second})
    serve = g(main, "liveScoreData", "onServe")
    first, second = score(main.get("firstTeamScore")), score(main.get("secondTeamScore"))
    if first is None and second is None and not periods:
        return None
    return {
        "first_team_score": first,
        "second_team_score": second,
        "team_on_serve": number(serve),
        "periods": periods,
    }


_TOTAL_COLUMN_SPORTS = ("2", "3", "7", "8")    # basketball, football, baseball, hockey: the total's column is named "T"
_NO_PERIOD_SPORTS = ("1",)                      # soccer: no score per period
_BASEBALL = "7"


def _scorecard(event_score, sport_id, team_swap):
    """`eventScore` -> the `eventScorecard` shape _scores() reads. The pages'
    own calls (controldata) carry the score of a started game as eventScore,
    by home and away, where the boards carry eventScorecard, by first and
    second team. This is the conversion the site's own script applies to
    them (index.js, 2026-12-03): the first team is the home one, the away
    one in a league that lists the away team first (its isTeamSwap). None
    when the answer has no score."""
    event_score = as_dict(event_score)
    first, second = ("awayScore", "homeScore") if team_swap else ("homeScore", "awayScore")
    current, main = as_dict(event_score.get("currentGamePartScore")), as_dict(event_score.get("mainScore"))
    first_score = current.get(first) if current.get(first) is not None else main.get(first)
    second_score = current.get(second) if current.get(second) is not None else main.get(second)
    if first_score in (None, "") or second_score in (None, ""):      # a 0 is a score
        return None
    meta = as_dict(event_score.get("metadata"))
    turn = meta.get("onServe") or meta.get("currentBattingTeam") or meta.get("inPossession") or meta.get("atBat")
    if turn and str(turn) not in ("1", "2"):
        swapped = (sport_id == _BASEBALL) != bool(team_swap)
        turn = {"home": "2" if swapped else "1", "away": "1" if swapped else "2"}.get(str(turn).lower(), turn)
    cards = [] if sport_id in _NO_PERIOD_SPORTS else [
        {"intervalName": part.get("name"), "firstTeamScore": part.get(first), "secondTeamScore": part.get(second)}
        for part in as_list(event_score.get("gamePartScores")) if isinstance(part, dict)]
    total = {"intervalName": "T" if sport_id in _TOTAL_COLUMN_SPORTS else "",
             "firstTeamScore": first_score, "secondTeamScore": second_score,
             "liveScoreData": {"onServe": turn} if turn else None}
    return {"mainScorecard": total, "scorecards": cards + [total]}


def _media(raw):
    return [{
        "provider": clean(m.get("providerName") or m.get("mediaProviderName")),
        "type": clean(m.get("mediaType") or m.get("mediaTypeName")),
        "id": _id(m.get("providerEventId") or m.get("mediaId")),
    } for m in as_list(raw) if isinstance(m, dict)]


def parse_event(raw, sports_by_id=None, leagues_by_id=None, team_swaps=None):
    """One event record, without its markets. `team_swaps` ({league id: its
    isTeamSwap}) says which team an eventScore's home and away scores belong to."""
    meta = as_dict(raw.get("metadata"))
    team_swap = (team_swaps or {}).get(_id(raw.get("leagueId")))
    sport = as_dict((sports_by_id or {}).get(_id(raw.get("sportId"))))
    league = as_dict((leagues_by_id or {}).get(_id(raw.get("leagueId"))))
    status = lower_snake(raw.get("status"))
    teams = sorted((t for t in as_list(raw.get("participants")) if isinstance(t, dict)),
                   key=lambda t: t.get("sortOrder") or 0)
    name = clean(raw.get("name"))
    return {
        "id": _id(raw.get("id")),
        "name": name,
        "link": refs.event_link(name, _id(raw.get("id")), raw.get("seoIdentifier")),
        "start_time": iso_utc(raw.get("startEventDate")),
        "status": status,
        "is_live": status == "started" if status else None,
        "participant_type": lower_snake(raw.get("eventParticipantType")),
        "sport": {"id": _id(raw.get("sportId")), "name": clean(sport.get("name"))},
        "league": {"id": _id(raw.get("leagueId")), "name": clean(league.get("name"))},
        "teams": [_team(t) for t in teams],
        "period": clean(g(raw, "liveGameState", "period")),
        "score": _scores(raw.get("eventScorecard"))
                 or _scores(_scorecard(raw.get("eventScore"), _id(raw.get("sportId")), team_swap)),
        "number_of_parts": number(meta.get("numberOfParts")),
        "seconds_per_part": number(meta.get("secondsInOnePart")),
        "settlement_time": iso_utc(meta.get("settlementDate")),
        "tags": _tags(raw.get("tags")),
        "media": _media(raw.get("media")),
    }


def _selection_participant(raw):
    stat = as_dict(raw.get("statistic"))
    return {
        "id": _id(raw.get("id")),
        "name": clean(raw.get("name")),
        "type": lower_snake(raw.get("type")),
        "role": lower_snake(raw.get("venueRole")),
        "team_id": _id(raw.get("teamId")),
        "stat_name": clean(stat.get("prefix")),
        "stat_value": number(stat.get("value")),
    }


def parse_selection(raw, show_unshown=True):
    """One selection (an outcome of a market) with its price. `show_unshown`
    False leaves out the two values the page's text does not show."""
    meta = as_dict(raw.get("metadata"))
    participants = as_list(raw.get("participants")) or ([raw["participant"]] if isinstance(raw.get("participant"), dict) else [])
    return {
        "id": _id(raw.get("id")),
        "label": clean(raw.get("label") or raw.get("name")),
        "odds": odds(raw.get("displayOdds")),
        "true_odds": number(raw.get("trueOdds")) if show_unshown else None,
        "line": number(raw.get("points")),
        "milestone": number(raw.get("milestoneValue")),
        "outcome_type": lower_snake(raw.get("outcomeType")),
        "is_main": flag(raw.get("main")),
        "bet_percent": percent(meta.get("betPercent")),
        "handle_percent": percent(meta.get("handlePercent")) if show_unshown else None,
        "score_home": number(meta.get("scoreHome")),
        "score_away": number(meta.get("scoreAway")),
        "participants": [_selection_participant(p) for p in participants if isinstance(p, dict)],
        "tags": _tags(raw.get("tags")),
    }


def parse_market(raw, selections=(), subcategory_names=None, show_unshown=True):
    """One market with its selections. `subcategory_names` ({id: name}) names its group."""
    market_type = as_dict(raw.get("marketType"))
    subcategory_id = _id(raw.get("subcategoryId"))
    return {
        "id": _id(raw.get("id")),
        "name": clean(raw.get("name")),
        "type": {"id": _id(market_type.get("id") or raw.get("marketTypeId")), "name": clean(market_type.get("name"))},
        "subcategory": {"id": subcategory_id, "name": (subcategory_names or {}).get(subcategory_id)},
        "is_main": flag(raw.get("main")),
        "is_suspended": raw.get("isSuspended") if isinstance(raw.get("isSuspended"), bool) else None,
        "tags": _tags(raw.get("tags")),
        "selections": [parse_selection(s, show_unshown) for s in selections],
    }


def _subcategory_names(raw):
    """{subcategory id: name} from every menu the answer carries (its own, and its events')."""
    names = {}
    menus = [as_list(raw.get("subcategories"))] + [as_list(e.get("subcategories")) for e in as_list(raw.get("events"))
                                                   if isinstance(e, dict)]
    for menu in menus:
        for sub in menu:
            if isinstance(sub, dict) and _id(sub.get("id")):
                names[_id(sub.get("id"))] = clean(sub.get("name"))
    return names


def parse_markets(raw, subcategory_names=None, show_unshown=True):
    """The markets of an answer, each with its selections, in the site's order."""
    by_market = {}
    for selection in as_list(raw.get("selections")):
        if isinstance(selection, dict):
            by_market.setdefault(_id(selection.get("marketId")), []).append(selection)
    names = {**_subcategory_names(raw), **(subcategory_names or {})}
    return [(_id(m.get("eventId")), parse_market(m, by_market.get(_id(m.get("id")), ()), names, show_unshown))
            for m in as_list(raw.get("markets")) if isinstance(m, dict)]


def _lookup(items, parse):
    return {item["id"]: item for item in (parse(i) for i in as_list(items) if isinstance(i, dict)) if item["id"]}


def board(raw, subcategory_names=None, show_unshown=True):
    """A board answer -> its events, each with its `markets`."""
    sports = _lookup(raw.get("sports"), parse_sport)
    leagues = _lookup(raw.get("leagues"), lambda l: parse_league(l, sports))
    team_swaps = {_id(l.get("id")): l.get("isTeamSwap") is True for l in as_list(raw.get("leagues")) if isinstance(l, dict)}
    by_event = {}
    for event_id, market in parse_markets(raw, subcategory_names, show_unshown):
        by_event.setdefault(event_id, []).append(market)
    events = []
    for event in as_list(raw.get("events")):
        if isinstance(event, dict):
            parsed = parse_event(event, sports, leagues, team_swaps)
            parsed["markets"] = by_event.get(parsed["id"], [])
            events.append(parsed)
    return events


def parse_league_details(raw):
    """A league's board answer -> the league with its sport and its menu."""
    sports = _lookup(raw.get("sports"), parse_sport)
    leagues = [parse_league(l, sports) for l in as_list(raw.get("leagues")) if isinstance(l, dict)]
    if not leagues:
        return None
    league = leagues[0]
    sport = sports.get(league["sport"]["id"]) or {}
    league["sport"] = {"id": league["sport"]["id"], "name": sport.get("name"), "slug": sport.get("slug"),
                       "link": sport.get("link")}
    league["regions"] = [clean(r.get("name")) for r in as_list(g(raw, "leagues", 0, "regions"))
                         if clean(as_dict(r).get("name"))]
    league["events_count"] = len(as_list(raw.get("events")))
    league["categories"] = parse_menu(raw.get("categories"), raw.get("subcategories"))
    return league


def parse_event_details(raw, menu_raw=None):
    """The event's own record, with the menu of its markets when `menu_raw` (the
    event's board answer) is given."""
    events = board({**raw, "markets": [], "selections": []})
    if not events:
        return None
    event = events[0]
    event.pop("markets", None)
    menu_event = as_dict(as_list(as_dict(menu_raw).get("events"))[0]) if as_list(as_dict(menu_raw).get("events")) else {}
    if not event["score"]:
        event["score"] = _scores(menu_event.get("eventScorecard"))
    event["categories"] = parse_menu(menu_event.get("categories"), menu_event.get("subcategories")) if menu_event else None
    return event


def event_menu(raw):
    """The menu an event's board answer carries: [(category), ...] as parse_menu gives it."""
    events = as_list(as_dict(raw).get("events"))
    event = as_dict(events[0]) if events else {}
    return parse_menu(event.get("categories"), event.get("subcategories"))


# ---- live ----------------------------------------------------------------------------

def _live_selection(raw):
    return {
        "id": _id(raw.get("providerOutcomeId")),
        "label": clean(raw.get("label")),
        "odds": {
            "american": american(raw.get("oddsAmerican")),
            "decimal": number(raw.get("oddsDecimalDisplay")),
            "fractional": clean(raw.get("oddsFractional")),
        },
        "true_odds": number(raw.get("oddsDecimal")) or None,
        "line": number(raw.get("line")),
        "participant": clean(raw.get("participant")),
        "is_main": flag(raw.get("main")),
        "tags": _tags(raw.get("tags")),
    }


def _live_market(raw, subcategory):
    return {
        "id": _id(raw.get("providerOfferId")),
        "name": clean(raw.get("label")),
        "subcategory": subcategory,
        "is_open": raw.get("isOpen") if isinstance(raw.get("isOpen"), bool) else None,
        "is_suspended": raw.get("isSuspended") if isinstance(raw.get("isSuspended"), bool) else None,
        "statistics": [{"name": clean(stat.get("prefix")), "value": number(stat.get("value"))}
                       for stat in as_list(g(raw, "statistics", "live")) if isinstance(stat, dict)],
        "selections": [_live_selection(o) for o in as_list(raw.get("outcomes"))
                       if isinstance(o, dict) and not o.get("hidden")],
    }


def _live_event(raw, sport, markets):
    status = as_dict(raw.get("eventStatus"))
    name = clean(raw.get("name"))
    teams = []
    for n in ("1", "2"):
        team_name = clean(raw.get(f"teamName{n}")) or clean(g(raw, f"team{n}", "name"))
        if team_name:
            teams.append({"id": _id(g(raw, f"team{n}", "teamId")), "name": team_name,
                          "short_name": clean(raw.get(f"teamShortName{n}"))})
    return {
        "id": _id(raw.get("eventId")),
        "name": name,
        "link": refs.event_link(name, _id(raw.get("eventId"))),
        "start_time": iso_utc(raw.get("startDate")),
        "status": lower_snake(status.get("state")),
        "is_live": status.get("state") == "STARTED" if status.get("state") else None,
        "sport": sport,
        "league": {"id": _id(raw.get("eventGroupId")), "name": clean(raw.get("eventGroupName"))},
        "teams": teams,
        "period": clean(status.get("period")),
        "clock": {
            "minute": status.get("minute") if isinstance(status.get("minute"), int) else None,
            "second": status.get("second") if isinstance(status.get("second"), int) else None,
            "is_running": status.get("isClockRunning") if isinstance(status.get("isClockRunning"), bool) else None,
        },
        "score": _scores(raw.get("eventScorecard")),
        "is_live_betting_offered": raw.get("liveBettingOffered") if isinstance(raw.get("liveBettingOffered"), bool) else None,
        "tags": _tags(raw.get("tags")),
        "media": _media(raw.get("mediaList")),
        "markets": markets,
    }


def parse_live_group(group):
    """One sport of a live view -> (sport, its live events with the offers the view shows for them)."""
    group = as_dict(group)
    sport = {"id": _id(group.get("displayGroupId")), "name": clean(group.get("name"))}
    events, seen = [], {}
    for sub in as_list(group.get("featuredSubcategories")):
        if not isinstance(sub, dict):
            continue
        offers = {}
        subcategory = {"id": _id(sub.get("subcategoryId")), "name": clean(sub.get("subcategoryName"))}
        for league in as_list(sub.get("featuredEventGroupSubcategories")):
            for row in as_list(as_dict(league).get("offers")):
                for offer in as_list(row):
                    if isinstance(offer, dict):
                        market = _live_market(offer, subcategory)
                        if market["selections"]:
                            offers.setdefault(_id(offer.get("eventId")), []).append(market)
        for event in as_list(sub.get("events")):
            if not isinstance(event, dict):
                continue
            event_id = _id(event.get("eventId"))
            if event_id in seen:
                seen[event_id]["markets"] += offers.get(event_id, [])
                continue
            parsed = _live_event(event, sport, offers.get(event_id, []))
            seen[event_id] = parsed
            events.append(parsed)
    return sport, events


def parse_live_leagues(group):
    """The leagues of one sport's live view that have a game on: [{id, name}],
    in the site's order. The view carries the games of the first league only;
    the others are named and loaded by the page one by one."""
    leagues = {}
    for sub in as_list(as_dict(group).get("featuredSubcategories")):
        for league in as_list(as_dict(sub).get("featuredEventGroupSubcategories")):
            league_id = _id(as_dict(league).get("eventGroupId"))
            if league_id and league_id not in leagues:
                leagues[league_id] = {"id": league_id, "name": clean(league.get("eventGroupName"))}
    return list(leagues.values())


def live_clocks(group):
    """{event id: clock} for the games a live view carries in full."""
    return {event["id"]: event["clock"] for event in parse_live_group(group)[1]}


def parse_live_sports(raw):
    """The live view of every sport -> (the sports with a game on, the total the site counts, the first sport's events)."""
    groups = [grp for grp in as_list(raw.get("featuredDisplayGroups")) if isinstance(grp, dict)]
    sports = [{"id": _id(grp.get("displayGroupId")), "name": clean(grp.get("name"))} for grp in groups]
    first = parse_live_group(groups[0])[1] if groups else []
    total = raw.get("totalLiveEvents") if isinstance(raw.get("totalLiveEvents"), int) else None
    return sports, total, first


def parse_live_sport(raw):
    """One sport's live view -> its live events."""
    return parse_live_group(raw.get("featuredDisplayGroup"))[1]


# ---- search --------------------------------------------------------------------------

def parse_search(raw, show_unshown=True):
    """A search answer -> {sports, matches, events}: the sports it found
    something in, the teams / players / leagues the text names, and the
    events with the markets the site lists for them."""
    raw = as_dict(raw)
    sports = [{"id": _id(t.get("id")), "name": clean(t.get("name"))} for t in as_list(raw.get("tabs"))
              if isinstance(t, dict) and refs.is_id(t.get("id"))]
    matches = []
    for link in as_list(raw.get("links")):
        if not isinstance(link, dict):
            continue
        matches.append({
            "id": _id(link.get("entityId")),
            "type": clean(link.get("entityType")),
            "name": clean(link.get("name")),
            "abbreviation": clean(link.get("abbreviation")),
            "sport_id": _id(link.get("sportId")),
            "league_id": _id(link.get("leagueId")),
            "image": clean(link.get("url")),
        })
    return {"sports": sports, "matches": matches, "events": board(raw, show_unshown=show_unshown)}


def parse_suggestions(raw):
    """The suggestions for a text. The site closes its list with the text
    itself (its only entry when it knows no suggestion): that one is left out."""
    found = [text for text in (clean(s) for s in as_list(raw.get("suggestions"))) if text]
    if found and found[-1] == clean(raw.get("searchText")):
        found = found[:-1]
    return found


def parse_trending(raw):
    return [text for text in (clean(s) for s in as_list(raw.get("recommendations"))) if text]


# ---- parlays -------------------------------------------------------------------------

def _leg(raw):
    return {
        "selection_id": _id(raw.get("selectionId")),
        "label": clean(raw.get("selectionLabel")),
        "market_id": _id(raw.get("marketId")),
        "event_id": _id(raw.get("eventId")),
        "league_id": _id(raw.get("leagueId")),
        "sport_id": _id(raw.get("sportId")),
        "is_same_game_parlay": raw.get("isSameGameParlay") is True,
        "participants": [{"id": _id(p.get("id")), "type": lower_snake(p.get("type")), "team_id": _id(p.get("teamId"))}
                         for p in as_list(raw.get("participants")) if isinstance(p, dict)],
    }


def parse_parlays(raw):
    """The ready-made parlays of an event, in the site's order: the event page
    lists them from the highest sortOrder down (as the answer itself does)."""
    cards = sorted((c for c in as_list(raw.get("contentCards")) if isinstance(c, dict)),
                   key=lambda c: c.get("sortOrder") or 0, reverse=True)
    return [{
        "id": _id(card.get("id")),
        "title": clean(card.get("title")),
        "subtitle": clean(card.get("subtitle")),
        "label": clean(card.get("cardLabel")),
        "type": clean(card.get("contentCardType")),
        "odds": odds(card.get("displayOdds")),
        "bet_count": card.get("betCount") if isinstance(card.get("betCount"), int) else None,
        "end_time": iso_utc(card.get("endDate")),
        "is_suspended": card.get("isSuspended") if isinstance(card.get("isSuspended"), bool) else None,
        "image": clean(card.get("backgroundImageUrl")),
        "tags": _tags(card.get("tags")),
        "legs": [_leg(leg) for leg in as_list(card.get("selections")) if isinstance(leg, dict)],
    } for card in cards]


# ---- price history -------------------------------------------------------------------

def parse_history_market(raw):
    """The history metadata of a market -> {market, event, windows, default_window,
    selections}; None when the site keeps no history for it (no selection)."""
    selections = [s for s in as_list(raw.get("selections")) if isinstance(s, dict)]
    markets = [m for m in as_list(raw.get("markets")) if isinstance(m, dict)]
    if not selections or not markets:
        return None
    sports = _lookup(raw.get("sports"), parse_sport)
    leagues = _lookup(raw.get("leagues"), lambda l: parse_league(l, sports))
    events = [parse_event(e, sports, leagues) for e in as_list(raw.get("events")) if isinstance(e, dict)]
    event = events[0] if events else None
    market = markets[0]
    return {
        "market": {"id": _id(market.get("id")), "name": clean(market.get("name")),
                   "is_suspended": market.get("isSuspended") if isinstance(market.get("isSuspended"), bool) else None},
        "event": event and {key: event[key] for key in ("id", "name", "link", "start_time", "status", "sport", "league")},
        "windows": [clean(w.get("type")) for w in as_list(raw.get("availableWindows")) if clean(as_dict(w).get("type"))],
        "default_window": clean(raw.get("defaultWindow")),
        "selections": [{
            "id": _id(s.get("id")),
            "label": clean(s.get("name") or s.get("label")),
            "odds": odds(s.get("displayOdds")),
            "probability": percent(g(s, "displayOdds", "priceGraphPercentage")),
        } for s in selections],
    }


def parse_history_points(raw, selection_id):
    """One selection's points of a prices answer -> [{time, probability, odds}], oldest first."""
    points = []
    for point in as_list(g(raw, "selections", selection_id, "points")):
        close = as_dict(as_dict(point).get("close"))
        probability = number(close.get("probability"))
        points.append({
            "time": iso_utc(point.get("timestamp")),
            "probability": None if probability is None else number(round(probability * 100, 2)),
            "odds": odds(close.get("displayOdds")),
        })
    return sorted(points, key=lambda p: p["time"] or "")


def history_frame(raw):
    """What a prices answer says about its window: {granularity, window_start, window_end}."""
    return {
        "granularity": clean(raw.get("granularity")),
        "window_start": iso_utc(raw.get("windowStart")),
        "window_end": iso_utc(raw.get("windowEnd")),
    }
