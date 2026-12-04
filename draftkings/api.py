"""The /draftkings/* endpoint functions (route_glue's route_table calls
them with the schema's loaded kwargs).

Caching (cache.cached_call) sits here, on the pieces several endpoints read
as well as on the answers:

  draftkings.sports        the sports menu: sports/list, and every sport
                           name or league slug that has to become an id
  draftkings.sport         one sport's leagues: leagues/list, and a league
                           link's slug -> id
  draftkings.league_menu   a league with its categories and subcategories:
                           leagues/details, and the names events/list
                           checks `category` / `subcategory` against
  draftkings.event_menu    the same for an event (events/markets)

events/live reads the live view of each sport for its leagues with a game
on, then the board of each of those leagues (the view carries the games of
the first league only), and keeps the started games.

events/parlays of a league reads the league's board for its next games, then
the parlays of each (one call per game, PARLAY_GAMES at most). A parlay that
spans two games comes with both, so they are kept once.

Which upstream call serves a board (fetch.py describes them):

  no subcategory   the board call of the league or the event (one call: an
                   event's whole category; of a league's category its first
                   subcategory, which events/list then names)
  a subcategory    the call the site's own page sends for it, which also
                   carries the share of bets and of money on each selection;
                   when the site refuses it, the board call, without shares
"""
from functools import partial

import config
from cache import cached_call
from draftkings import cache_config as ttl
from draftkings import parsers, refs
from draftkings.fetch import (PRICES_PER_CALL, DraftkingsBadRequest, DraftkingsNotFound, DraftkingsUpstreamError,
                              fetch_event, fetch_event_markets, fetch_event_menu, fetch_event_subcategory,
                              fetch_history_market, fetch_history_prices, fetch_league, fetch_league_subcategory,
                              fetch_live_sport, fetch_live_sports, fetch_main_lines, fetch_parlays, fetch_search,
                              fetch_sport_leagues, fetch_sports, fetch_suggestions, fetch_trending)
from scraper_utils import fanout

LIVE_SPORT_WORKERS = 3  # the live view is one call per sport with a game on (7 sports on 2026-12-04) ...
LIVE_WORKERS = 4        # ... and one board call per league with a game on (8 tennis leagues at once on 2026-12-04)
PARLAY_GAMES = 10       # a league's next games whose parlays are read, soonest first: the site makes them for the
                        # next day or two (NBA: 4 games on the board and 9-10 parlays each, 6 of them shared, 2026-12-04)
PARLAY_WORKERS = 4
HISTORY_WORKERS = 4     # a market's history is one call per 5 selections
_FALLBACK = (DraftkingsBadRequest, DraftkingsUpstreamError)
_PART_ERRORS = (DraftkingsBadRequest, DraftkingsUpstreamError, DraftkingsNotFound)   # a part that fails is left out of a combined answer
_SUMMARY_KEYS = ("id", "name", "link", "start_time", "status", "sport", "league")


def _show_unshown():
    return bool(config.DRAFTKINGS_SHOW_UNSHOWN_ODDS)


def _public(event):
    """The event as it is returned: without the ids only the site's own
    plumbing uses (a stats or stream provider's id of the game, a team's
    retail rotation number) unless config.DRAFTKINGS_SHOW_PROVIDER_IDS."""
    if event and not config.DRAFTKINGS_SHOW_PROVIDER_IDS:
        for medium in event.get("media") or []:
            medium.pop("id", None)
        for team in event.get("teams") or []:
            team.pop("rotation_number", None)
    return event


def _board(raw, names=None):
    return [_public(event) for event in parsers.board(raw, names, _show_unshown())]


# ---- sports and leagues --------------------------------------------------------------

def _fetch_sports():
    return parsers.parse_sports(fetch_sports())


def _sports():
    return cached_call("draftkings.sports", {}, _fetch_sports, ttl.CATALOGUE_CACHE)


def _fetch_sport(sport_id):
    return parsers.parse_sport_leagues(fetch_sport_leagues(sport_id))


def _sport(sport_id):
    """One sport with its leagues (cached). Unknown id -> NotFound."""
    try:
        return cached_call("draftkings.sport", {"sport_id": sport_id}, _fetch_sport, ttl.CATALOGUE_CACHE)
    except DraftkingsNotFound:
        raise DraftkingsNotFound(f"sport {sport_id} not found")


def _known_sport(ref):
    """A sport param (an id or a slug) -> its row of the sports menu. Unknown -> NotFound."""
    for sport in _sports()["sports"]:
        if ref in (sport["id"], sport["slug"]):
            return sport
    raise DraftkingsNotFound(f"sport {ref!r} not found; /draftkings/sports/list has every sport")


def _league_id(ref):
    """A league param -> its id: an id as it is, '<sport>/<league>' (a link)
    through that sport's leagues, a bare slug through the featured leagues."""
    if refs.is_id(ref):
        return ref
    if "/" in ref:
        sport_ref, _, league_slug = ref.partition("/")
        leagues = _sport(_known_sport(sport_ref)["id"])["leagues"]
    else:
        league_slug, leagues = ref, _sports()["featured_leagues"]
    for league in leagues:
        if league["slug"] == league_slug or refs.slug(league["slug"]) == refs.slug(league_slug):
            return league["id"]
    hint = "" if "/" in ref else " among the leagues the site features; pass its id or its link"
    raise DraftkingsNotFound(f"league {league_slug!r} not found{hint}")


def sports_list():
    return {"sports": _sports()["sports"]}


def leagues_list(sport=None):
    if sport is None:
        return {"sport": None, "leagues": _sports()["featured_leagues"]}
    return _sport(_known_sport(sport)["id"])


def _fetch_league_menu(league_id):
    league = parsers.parse_league_details(fetch_league(league_id))
    if not league:
        raise DraftkingsNotFound(f"league {league_id} not found")
    # the board names the league without its slug: the sport's menu has it
    listed = fanout.soft(lambda: _sport(league["sport"]["id"])["leagues"], [], (DraftkingsNotFound, DraftkingsUpstreamError))()
    for row in listed:
        if row["id"] == league["id"]:
            league["slug"], league["link"] = row["slug"], row["link"]
    return league


def _league_menu(league_id):
    """A league with its sport and its menu (cached). Unknown id -> NotFound."""
    try:
        return cached_call("draftkings.league_menu", {"league_id": league_id}, _fetch_league_menu, ttl.MENU_CACHE)
    except DraftkingsNotFound:
        raise DraftkingsNotFound(f"league {league_id} not found")


def league_details(league):
    return _league_menu(_league_id(league))


# ---- a category and a subcategory of a menu ------------------------------------------

def _matches(group, ref):
    return ref == group["id"] or (not refs.is_id(ref) and refs.slug(group["name"]) == ref)


def _pick(menu, category, subcategory, where):
    """The (category, subcategory) of `menu` the params name, each {id, name}
    or None. A name the menu does not have is a ValueError naming its param."""
    found_category = None
    if category is not None:
        found_category = next((c for c in menu if _matches(c, category)), None)
        if not found_category:
            raise ValueError(f"category: {category!r} is not a category of {where}; its menu lists them.")
    if subcategory is None:
        return _named(found_category), None
    for candidate in ([found_category] if found_category else menu):
        for sub in candidate["subcategories"]:
            if _matches(sub, subcategory):
                return _named(candidate), _named(sub)
    inside = f" under {found_category['name']!r}" if found_category else ""
    raise ValueError(f"subcategory: {subcategory!r} is not a subcategory of {where}{inside}; its menu lists them.")


def _named(group):
    return {"id": group["id"], "name": group["name"]} if group else None


def _names(menu):
    return {sub["id"]: sub["name"] for category in menu for sub in category["subcategories"]}


def _group_of(markets, menu):
    """The (category, subcategory) a board's markets belong to, when they share one subcategory."""
    ids = {market["subcategory"]["id"] for market in markets if market["subcategory"]["id"]}
    if len(ids) != 1:
        return None, None
    sub_id = ids.pop()
    for category in menu:
        for sub in category["subcategories"]:
            if sub["id"] == sub_id:
                return _named(category), _named(sub)
    return None, None


# ---- events of a league --------------------------------------------------------------

def _league_events(league_id, category_id, subcategory_id):
    if subcategory_id is None:
        raw = fetch_league(league_id, category_id)
        return _board(raw)
    names = _names(_league_menu(league_id)["categories"])
    try:
        raw = fetch_league_subcategory(league_id, subcategory_id)
    except _FALLBACK:
        raw = fetch_league(league_id, category_id, subcategory_id)
    return _board(raw, names)


def events_list(league, category=None, subcategory=None):
    league_id = _league_id(league)
    menu = _league_menu(league_id)
    picked_category, picked_subcategory = _pick(menu["categories"], category, subcategory, "this league")
    data = {"league_id": league_id, "category_id": picked_category and picked_category["id"],
            "subcategory_id": picked_subcategory and picked_subcategory["id"]}
    events = cached_call("draftkings.league_events", data, _league_events, ttl.ODDS_CACHE)
    if not picked_subcategory:
        # a league's board is ONE subcategory, also when only a category is named (that category's first): the answer names it
        category, subcategory = _group_of([m for e in events for m in e["markets"]], menu["categories"])
        if not picked_category or (category and category["id"] == picked_category["id"]):
            picked_category, picked_subcategory = picked_category or category, subcategory
    return {
        "league": {key: menu[key] for key in ("id", "name", "slug", "link", "sport")},
        "category": picked_category,
        "subcategory": picked_subcategory,
        "events": events,
    }


# ---- one event -----------------------------------------------------------------------

def _fetch_event_menu(event_id):
    return parsers.event_menu(fetch_event_menu(event_id))


def _event_menu(event_id):
    """An event's menu of categories and subcategories (cached). Unknown id -> NotFound."""
    return cached_call("draftkings.event_menu", {"event_id": event_id}, _fetch_event_menu, ttl.MENU_CACHE)


def _event_details(event):
    raw, menu_raw = fanout.per_call([partial(fetch_event, event),
                                     fanout.soft(partial(fetch_event_menu, event), None, _FALLBACK)], 2)
    details = _public(parsers.parse_event_details(raw, menu_raw))
    if not details:
        raise DraftkingsNotFound(f"event {event} not found")
    return details


def event_details(event):
    return cached_call("draftkings.event_details", {"event": event}, _event_details, ttl.EVENT_CACHE)


def _event_board(raw, names=None):
    events = _board(raw, names)
    if not events:
        raise DraftkingsUpstreamError("the event's board answered no event")
    return events[0]


def _event_markets(event_id, category_id, subcategory_id):
    if subcategory_id is None:
        return _event_board(fetch_event_markets(event_id, category_id))
    names = _names(_event_menu(event_id))
    try:
        raw, markets_raw = fanout.per_call([partial(fetch_event, event_id),
                                            partial(fetch_event_subcategory, event_id, subcategory_id)], 2)
    except _FALLBACK:
        event = _event_board(fetch_event_markets(event_id, category_id), names)
        event["markets"] = [m for m in event["markets"] if m["subcategory"]["id"] == subcategory_id]
        return event
    event = _event_board({**raw, "markets": [], "selections": []})
    event["markets"] = [market for _, market in parsers.parse_markets(markets_raw, names, _show_unshown())]
    return event


def event_markets(event, category=None, subcategory=None):
    picked_category = picked_subcategory = None
    if category is not None or subcategory is not None:
        picked_category, picked_subcategory = _pick(_event_menu(event), category, subcategory, "this event")
    data = {"event_id": event, "category_id": picked_category and picked_category["id"],
            "subcategory_id": picked_subcategory and picked_subcategory["id"]}
    found = cached_call("draftkings.event_markets", data, _event_markets, ttl.ODDS_CACHE)
    markets = found["markets"]
    return {**{key: value for key, value in found.items() if key != "markets"},
            "category": picked_category, "subcategory": picked_subcategory, "markets": markets}


def _events_odds(events):
    found = {event["id"]: event for event in _board(fetch_main_lines(events))}
    if not found:
        raise DraftkingsNotFound("none of these events was found")
    return {
        "events": [found[event_id] for event_id in events if event_id in found],
        "not_found": [event_id for event_id in events if event_id not in found],
    }


def events_odds(events):
    return cached_call("draftkings.events_odds", {"events": events}, _events_odds, ttl.ODDS_CACHE)


def _summary(event):
    return {key: event[key] for key in _SUMMARY_KEYS}


def _event_parlays(event):
    raw, parlays_raw = fanout.per_call([partial(fetch_event, event), partial(fetch_parlays, event)], 2)
    details = parsers.parse_event_details(raw)
    if not details:
        raise DraftkingsNotFound(f"event {event} not found")
    return {"events": [_summary(details)], "parlays": parsers.parse_parlays(parlays_raw)}


def _league_parlays(league_id):
    """The parlays of a league's next games: its board names the games (none
    in the off-season: no parlay, not an error)."""
    board = cached_call("draftkings.league_events", {"league_id": league_id, "category_id": None, "subcategory_id": None},
                        _league_events, ttl.ODDS_CACHE)
    games = sorted((event for event in board if event["participant_type"] == "two_team"),
                   key=lambda event: event["start_time"] or "")[:PARLAY_GAMES]
    answers = fanout.per_call([fanout.soft(partial(fetch_parlays, game["id"]), None, _PART_ERRORS) for game in games],
                              PARLAY_WORKERS)
    parlays, seen = [], set()
    for answer in answers:
        for parlay in parsers.parse_parlays(answer or {}):
            if parlay["id"] not in seen:
                seen.add(parlay["id"])
                parlays.append(parlay)
    return {"events": [_summary(game) for game in games], "parlays": parlays}


def event_parlays(league=None, event=None):
    if event is not None:
        return cached_call("draftkings.event_parlays", {"event": event}, _event_parlays, ttl.PARLAYS_CACHE)
    return cached_call("draftkings.league_parlays", {"league_id": _league_id(league)}, _league_parlays,
                       ttl.PARLAYS_CACHE)


# ---- live ----------------------------------------------------------------------------

def _live_league_events(league_id):
    """The games of one league that have started, from its board (which has the score)."""
    return [event for event in _board(fetch_league(league_id)) if event["is_live"]]


def _live_group_events(group):
    """Every live game of one sport of a live view. The view names the
    sport's leagues with a game on and carries the games of the first only,
    so each league's own board is read; the view adds the clock where it has one."""
    leagues = parsers.parse_live_leagues(group)
    clocks = parsers.live_clocks(group)
    boards = fanout.per_call([fanout.soft(partial(_live_league_events, league["id"]), [], _PART_ERRORS)
                              for league in leagues], LIVE_WORKERS)
    no_clock = {"minute": None, "second": None, "is_running": None}
    return [_with_clock(event, clocks.get(event["id"]) or dict(no_clock)) for board in boards for event in board]


def _with_clock(event, clock):
    """The event with its `clock` right after `period`."""
    placed = {}
    for key, value in event.items():
        placed[key] = value
        if key == "period":
            placed["clock"] = clock
    return placed


def _live_sport_events(sport_id):
    """The live games of one sport; a sport with no game on answers 404 upstream."""
    try:
        return _live_group_events(fetch_live_sport(sport_id).get("featuredDisplayGroup"))
    except DraftkingsNotFound:
        return []


def _events_live(sport_id):
    if sport_id is not None:
        events = _live_sport_events(sport_id)
        sports = [events[0]["sport"]] if events else []
        total = len(events)
    else:
        raw = fetch_live_sports()
        sports, total, _ = parsers.parse_live_sports(raw)
        groups = [group for group in raw.get("featuredDisplayGroups") or [] if isinstance(group, dict)]
        first = _live_group_events(groups[0]) if groups else []
        rest = fanout.per_call([partial(_live_sport_events, sport["id"]) for sport in sports[1:]], LIVE_SPORT_WORKERS)
        events = first + [event for group in rest for event in group]
    counts = {}
    for event in events:
        counts[event["sport"]["id"]] = counts.get(event["sport"]["id"], 0) + 1
    return {
        "total_live_events": total,
        "sports": [{"id": sport["id"], "name": sport["name"], "events_count": counts.get(sport["id"], 0)}
                   for sport in sports],
        "events": events,
    }


def events_live(sport=None):
    sport_id = _known_sport(sport)["id"] if sport is not None else None
    return cached_call("draftkings.events_live", {"sport_id": sport_id}, _events_live, ttl.LIVE_CACHE)


# ---- search --------------------------------------------------------------------------

def _events_search(query, sport_id):
    raw = fetch_search(query, sport_id)
    found = parsers.parse_search(raw, _show_unshown())
    return {"query": query, **found, "events": [_public(event) for event in found["events"]]}


def events_search(query, sport=None):
    sport_id = _known_sport(sport)["id"] if sport is not None else None
    return cached_call("draftkings.events_search", {"query": query, "sport_id": sport_id}, _events_search,
                       ttl.SEARCH_CACHE)


def _search_suggestions(query):
    return {"query": query, "suggestions": parsers.parse_suggestions(fetch_suggestions(query))}


def search_suggestions(query):
    return cached_call("draftkings.search_suggestions", {"query": query}, _search_suggestions, ttl.SUGGESTIONS_CACHE)


def _search_trending():
    return {"searches": parsers.parse_trending(fetch_trending())}


def search_trending():
    return cached_call("draftkings.search_trending", {}, _search_trending, ttl.TRENDING_CACHE)


# ---- price history -------------------------------------------------------------------

def _market_history(market, window):
    found = parsers.parse_history_market(fetch_history_market(market))
    if not found:
        raise DraftkingsNotFound(f"the site keeps no price history for market {market}")
    # the windows the site's chart offers for this market are named in the answer; the prices call
    # answers the others too (a month of a game's prices every 6 hours), so any window is asked
    window = window or found["default_window"] or (found["windows"] or ["1W"])[0]
    ids = [selection["id"] for selection in found["selections"]]
    chunks = [ids[i:i + PRICES_PER_CALL] for i in range(0, len(ids), PRICES_PER_CALL)]
    answers = fanout.per_call([partial(fetch_history_prices, chunk, window) for chunk in chunks], HISTORY_WORKERS)
    selections = []
    for chunk, answer in zip(chunks, answers):
        for selection_id in chunk:
            selection = next(s for s in found["selections"] if s["id"] == selection_id)
            selections.append({**selection, "points": parsers.parse_history_points(answer, selection_id)})
    return {
        "market": found["market"],
        "event": found["event"],
        "window": window.lower(),
        "available_windows": [w.lower() for w in found["windows"]],
        **parsers.history_frame(answers[0]),
        "selections": selections,
    }


def market_history(market, window=None):
    return cached_call("draftkings.market_history", {"market": market, "window": window}, _market_history,
                       ttl.HISTORY_CACHE)
