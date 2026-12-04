"""DraftKings Sportsbook transport: plain curl_cffi with chrome TLS on the
JSON calls sportsbook.draftkings.com's own pages make. No browser, no login,
no cookie and no token. One session per request thread on the exit
config.DRAFTKINGS_EXIT names (the server's own IP in production); a
retryable failure drops the session, so the retry rides a fresh connection.

Everything is on one host, sportsbook-nash.draftkings.com. The site keeps a
copy per state (US-NJ-SB, US-NY-SB, ...); the answers of New Jersey, New
York, Colorado and Ontario were byte-identical on 2026-12-03, so one site,
config.DRAFTKINGS_SITE, is asked.

  the menus
    navigation/<key>/v3/nav/sports              every sport, and the featured leagues
    navigation/<key>/v3/nav/sports/<id>         the leagues of one sport

  a league (the board of a league page)
    <key>/v1/leagues/<id>[/categories/<c>[/subcategories/<s>]]
                 events, markets and selections of one market group (the
                 main lines when none is named), with the league's whole
                 menu of categories and subcategories. A category or
                 subcategory the league does not have answers 200 with no
                 event. Unknown league: 404.
    controldata/league/leagueSubcategory/v1/markets
                 the call the league page itself sends for one subcategory;
                 with include=MarketSplits each selection also carries the
                 share of bets and of money on it.

  an event
    pagedata/event/v1/events?eventIds=<id>      the event's own record. Unknown: 404.
    <key>/v1/events/<id>/categories[/<c>]       the event with its menu and the
                 markets of one category (the "popular" set when none is
                 named, ~600 KB for an NBA game). Unknown event: 404.
    controldata/event/eventSubcategory/v1/markets
                 the event page's own call for one subcategory, with the
                 bet and money shares.
    controldata/home/primaryMarkets/v1/markets  the main lines of many events
                 in one call (`id in (...)`); ids it does not know are left out.
    prepacks/event/v2/events/contentcards/all   the ready-made parlays of an event

  live
    views/<key>/v1/sports/live                  the sports with a game on now
    views/<key>/v1/sports/<id>/live             one sport's leagues with a game on. Only the
                 first league comes with its games (and their clock); the page
                 loads the others league by league, and so does api.py, from
                 each league's board, which has the score of a started game.
                 A sport with no game on answers 404.

  search (needs the x-pe-* headers, else 400)
    search/v5/search/?searchText=&resultType=Sportsbook[&tabId=<sport id>]
    search/v5/search/autocomplete, search/v5/search/recommendations

  price history
    selectiontimeline/v1/metadata?marketId=     the market's selections and windows. Unknown: 404.
    selectiontimeline/v1/prices?selectionIds=a,b&window=1W&projection=slim
                 at most 5 selection ids per call.

The controldata calls accept only the filter text the pages send; another
shape answers 400.

Failure taxonomy (scraper_errors, mapped to HTTP by route_glue):
  DraftkingsUpstreamError  transport failure / 5xx / unexpected body        retryable
  DraftkingsBlocked        403 "Access Denied" / 429 / a non-JSON page      retryable
  DraftkingsBadRequest     the site rejected the call (400)                 never retried
  DraftkingsNotFound       unknown league / event / market (404)            never retried
"""
import random
import threading
from urllib.parse import quote

import config
import egress
from scraper_errors import BadRequest, Blocked, NotFound, UpstreamError
from draftkings.refs import SITE
from scraper_utils import retry, sessions

IMPERSONATE = "chrome"
TIMEOUT = 25

HOST = "https://sportsbook-nash.draftkings.com"
PRICES_PER_CALL = 5         # "selectionIds must contain 1-5 ids." (2026-12-03)
MENU_ONLY_CATEGORY = 0      # a category no event has: the answer is the event and its menu, without a market
NO_BET_BUILDER = "tags/all(t: t ne 'SportcastBetBuilder')"      # the pages leave these markets out of every board


class DraftkingsUpstreamError(UpstreamError):
    """Transport failure, 5xx or an unexpected payload — retryable."""


class DraftkingsBlocked(DraftkingsUpstreamError, Blocked):
    """403 / 429, or a page where JSON was expected — retryable."""


class DraftkingsBadRequest(BadRequest):
    """The site rejected the call (HTTP 400) — never retried."""


class DraftkingsNotFound(NotFound):
    """No such league, event or market — never retried."""


# ---- what the pages send -------------------------------------------------------------

def _site():
    return config.DRAFTKINGS_SITE                       # "US-NJ-SB"


def _site_key():
    """The site's name inside a path: US-NJ-SB -> dkusnj."""
    return "dk" + _site().rsplit("-", 1)[0].replace("-", "").lower()


def _location():
    """What the pages send as x-pe-loc: US-NJ-SB -> US-NJ."""
    return _site().rsplit("-", 1)[0]


def _trace():
    """The tracing headers the pages' monitoring adds: new ids on every call."""
    trace, span = random.getrandbits(63), random.getrandbits(63)
    return {
        "traceparent": f"00-{trace:032x}-{span:016x}-01",
        "tracestate": "dd=s:1;o:rum",
        "x-datadog-origin": "rum",
        "x-datadog-parent-id": str(span),
        "x-datadog-sampling-priority": "1",
        "x-datadog-trace-id": str(trace),
    }


def _base_headers():
    """Sent with every call (samples: p7-07, the live page's league lookups)."""
    return {
        "accept": "*/*",
        "origin": SITE,
        "priority": "u=1, i",
        "referer": SITE + "/",
        "sec-fetch-dest": "empty",
        "sec-fetch-mode": "cors",
        "sec-fetch-site": "same-site",
        "x-pe-cn": "web",
        "x-pe-cv": config.DRAFTKINGS_CLIENT_VERSION,
        "x-pe-ep": "SB",
        "x-pe-loc": _location(),
    }


def _widget(feature, page, widget="cms", version="6.0.3"):
    """What a page widget adds to its data calls (samples: p4-05, p5-11, p10-06, p10-07, p10-08)."""
    return {
        "content-type": "application/json charset=utf-8",
        "x-client-feature": feature,
        "x-client-name": "web",
        "x-client-page": page,
        "x-client-version": config.DRAFTKINGS_CLIENT_VERSION,
        "x-client-widget-name": widget,
        "x-client-widget-version": version,
    }


# one dict per kind of call: what it adds to the base headers
KINDS = {
    "menu": lambda: {},
    "league": lambda: _widget("leagueSubcategory", "league"),
    "event": lambda: _widget("undefined", "event"),
    "event_markets": lambda: _widget("eventSubcategory", "event"),
    "primary": lambda: _widget("primaryMarkets", "home"),
    "parlays": lambda: _widget("contentcards", "event", "ContentCardsWidget", "6.0.1"),
    "live": lambda: {"accept": "application/json", "x-client-feature": "cms", "x-client-page": "live"},
    "search": lambda: {},
}


def _headers(kind):
    return {**_base_headers(), **KINDS[kind](), **_trace()}


# ---- sessions ------------------------------------------------------------------------

# One curl session per request thread (a curl handle must not be shared
# across threads). The calls are stateless: no cookie or token is carried.
_local = threading.local()


def _session():
    return sessions.thread_session(
        _local, lambda: egress.exit_session(config.DRAFTKINGS_EXIT, impersonate=IMPERSONATE))


def _drop_session():
    """Close the thread's session so the retry rides a fresh connection / exit."""
    sessions.drop(_local)


def _retrying(fn):
    """fn() under the shared retry policy: only DraftkingsUpstreamError
    (Blocked included) is retried; NotFound and BadRequest surface at once."""
    return retry.run(fn, config, DraftkingsUpstreamError, lambda e: _drop_session())


# ---- one request ---------------------------------------------------------------------

def _query(params):
    """The query string as the pages write it: every value percent-encoded in
    full (`$filter=id eq '1'` -> %24filter%3Did%20eq%20%271%27)."""
    return "&".join(f"{name}={quote(str(value), safe='')}" for name, value in params)


def _error_status(resp):
    """The site's own error of a failed call: (code, message), ('', '') for another body."""
    try:
        status = resp.json().get("errorStatus") or {}
        return str(status.get("code") or ""), str(status.get("developerMessage") or "")[:200]
    except Exception:
        return "", ""


def _classify(resp, label):
    """A 200 passes. 404 with the site's JSON error -> NotFound; 400 ->
    BadRequest with the site's code; 403 / 429 -> Blocked; anything else
    (a 404 page of the edge included) -> upstream error."""
    status = resp.status_code
    if status == 200:
        return
    if status in (403, 429):
        raise DraftkingsBlocked(f"HTTP {status} for {label}")
    code, message = _error_status(resp)
    if status == 404 and code:
        raise DraftkingsNotFound(f"{label} not found")
    if status == 400:
        raise DraftkingsBadRequest(f"the site rejected {label}: {code or 'HTTP 400'} {message}".strip())
    raise DraftkingsUpstreamError(f"HTTP {status} for {label}")


def _get(path, params, kind, label, empty=()):
    """GET -> the decoded JSON object. A status listed in `empty` answers None."""
    url = HOST + path + ("?" + _query(params) if params else "")

    def once():
        try:
            resp = _session().get(url, headers=_headers(kind), timeout=TIMEOUT)
        except Exception as e:
            raise DraftkingsUpstreamError(f"request failed for {label}: {type(e).__name__}: {e}")
        if resp.status_code in empty:
            return None
        _classify(resp, label)
        try:
            payload = resp.json()
        except Exception:
            raise DraftkingsBlocked(f"non-JSON answer for {label}: {resp.text[:120]!r}")
        if not isinstance(payload, dict):
            raise DraftkingsUpstreamError(f"unexpected payload for {label}: {resp.text[:120]!r}")
        return payload
    return _retrying(once)


def _content(path):
    """A path of the content API as the pages call it, under the site asked."""
    return f"/sites/{_site()}/api/sportscontent{path}"


def _keyed(path):
    """A path of the content API that names the site by its key (dkusnj)
    instead: the menus, the league and event boards, the live views."""
    return f"/api/sportscontent{path}"


def _expect(payload, key, label):
    if not isinstance(payload.get(key), list):
        raise DraftkingsUpstreamError(f"{label} answered no {key}: {str(payload)[:120]!r}")
    return payload


# ---- the menus -----------------------------------------------------------------------

def fetch_sports():
    """Every sport, and the leagues the site features."""
    payload = _get(_keyed(f"/navigation/{_site_key()}/v3/nav/sports"), (), "menu", "sports")
    return _expect(payload, "sports", "sports")


def fetch_sport_leagues(sport_id):
    """The leagues of one sport. Unknown sport -> NotFound."""
    payload = _get(_keyed(f"/navigation/{_site_key()}/v3/nav/sports/{sport_id}"), (), "menu", f"sport {sport_id}")
    return _expect(payload, "leagues", f"sport {sport_id}")


# ---- a league ------------------------------------------------------------------------

def fetch_league(league_id, category_id=None, subcategory_id=None):
    """A league's board for one market group (its main lines when none is
    named), with its menu. Unknown league -> NotFound."""
    path = f"/{_site_key()}/v1/leagues/{league_id}"
    if category_id is not None:
        path += f"/categories/{category_id}"
        if subcategory_id is not None:
            path += f"/subcategories/{subcategory_id}"
    payload = _get(_keyed(path), (), "league", f"league {league_id}")
    return _expect(payload, "events", f"league {league_id}")


def fetch_league_subcategory(league_id, subcategory_id):
    """The league page's own call for one subcategory, with the share of bets
    and of money on each selection. A league or subcategory the site does
    not have answers no event."""
    params = (
        ("isBatchable", "false"),
        ("templateVars", league_id),
        ("eventsQuery", f"$filter=leagueId eq '{league_id}' AND "
                        f"clientMetadata/Subcategories/any(s: s/Id eq '{subcategory_id}')"),
        ("marketsQuery", f"$filter=clientMetadata/subCategoryId eq '{subcategory_id}' AND {NO_BET_BUILDER}"),
        ("include", "Events,MarketSplits"),
        ("entity", "events"),
    )
    payload = _get(_content("/controldata/league/leagueSubcategory/v1/markets"), params, "league",
                   f"league {league_id} subcategory {subcategory_id}")
    return _expect(payload, "events", f"league {league_id} subcategory {subcategory_id}")


# ---- an event ------------------------------------------------------------------------

def fetch_event(event_id):
    """The event's own record. Unknown event -> NotFound."""
    payload = _get(_content("/pagedata/event/v1/events"), (("eventIds", event_id),), "event", f"event {event_id}")
    if not _expect(payload, "events", f"event {event_id}")["events"]:
        raise DraftkingsNotFound(f"event {event_id} not found")
    return payload


def fetch_event_markets(event_id, category_id=None):
    """The event with its menu and the markets of one category (the site's
    "popular" set when none is named). Unknown event -> NotFound."""
    path = f"/{_site_key()}/v1/events/{event_id}/categories"
    if category_id is not None:
        path += f"/{category_id}"
    payload = _get(_keyed(path), (), "event_markets", f"event {event_id}")
    if not _expect(payload, "events", f"event {event_id}")["events"]:
        raise DraftkingsNotFound(f"event {event_id} not found")
    return payload


def fetch_event_menu(event_id):
    """The event with its menu of categories and subcategories, without a market."""
    return fetch_event_markets(event_id, MENU_ONLY_CATEGORY)


def fetch_event_subcategory(event_id, subcategory_id):
    """The event page's own call for one subcategory: its markets and
    selections with the share of bets and of money on each (no event record)."""
    params = (
        ("isBatchable", "false"),
        ("templateVars", event_id),
        ("marketsQuery", f"$filter=eventId eq '{event_id}' AND "
                         f"clientMetadata/subCategoryId eq '{subcategory_id}' AND {NO_BET_BUILDER}"),
        ("include", "MarketSplits"),
        ("entity", "markets"),
    )
    payload = _get(_content("/controldata/event/eventSubcategory/v1/markets"), params, "event_markets",
                   f"event {event_id} subcategory {subcategory_id}")
    return _expect(payload, "markets", f"event {event_id} subcategory {subcategory_id}")


def fetch_main_lines(event_ids):
    """The main lines of many events in one call, with the share of bets and
    of money on each selection. Ids the site does not know are left out."""
    listed = ",".join(f"'{event_id}'" for event_id in event_ids)
    params = (
        ("eventsQuery", f"$filter=id in ({listed})"),
        ("marketsQuery", "$filter=tags/any(t: t eq 'PrimaryMarket')"),
        ("include", "Events,MarketSplits"),
        ("entity", "events"),
        ("isBatchable", "true"),
    )
    payload = _get(_content("/controldata/home/primaryMarkets/v1/markets"), params, "primary",
                   f"{len(event_ids)} events")
    return _expect(payload, "events", "the main lines")


def fetch_parlays(event_id):
    """The ready-made parlays of an event (none: an empty list)."""
    payload = _get(_content("/prepacks/event/v2/events/contentcards/all"), (("entityIds", event_id),),
                   "parlays", f"parlays of event {event_id}")
    return _expect(payload, "contentCards", f"parlays of event {event_id}")


# ---- live ----------------------------------------------------------------------------

def fetch_live_sports():
    """The sports with a game on now, and the live games of the first of them."""
    payload = _get(_keyed(f"/views/{_site_key()}/v1/sports/live"), (), "live", "live sports")
    if "featuredDisplayGroups" not in payload and "totalLiveEvents" not in payload:
        raise DraftkingsUpstreamError(f"live sports answered no list: {str(payload)[:120]!r}")
    return payload


def fetch_live_sport(sport_id):
    """The live games of one sport (none: no event)."""
    return _get(_keyed(f"/views/{_site_key()}/v1/sports/{sport_id}/live"), (), "live", f"live games of sport {sport_id}")


# ---- search --------------------------------------------------------------------------

def fetch_search(text, sport_id=None):
    """What the site's search box answers: events with their markets, and
    the teams, players and leagues the text names. With a sport, only that
    sport's tab of the answer; a sport the text finds nothing in answers
    HTTP 410, returned here as None."""
    params = [("searchText", text)]
    if sport_id:
        params.append(("tabId", sport_id))
    params.append(("resultType", "Sportsbook"))
    payload = _get("/api/search/v5/search" + ("" if sport_id else "/"), params, "search", f"search {text!r}",
                   empty=(410,) if sport_id else ())
    return payload if payload is None else _expect(payload, "events", f"search {text!r}")


def fetch_suggestions(text):
    payload = _get("/api/search/v5/search/autocomplete", (("searchText", text), ("resultType", "Sportsbook")),
                   "search", f"suggestions {text!r}")
    return _expect(payload, "suggestions", f"suggestions {text!r}")


def fetch_trending():
    payload = _get("/api/search/v5/search/recommendations", (("resultType", "Sportsbook"),), "search", "trending searches")
    return _expect(payload, "recommendations", "trending searches")


# ---- price history -------------------------------------------------------------------

def fetch_history_market(market_id):
    """The market, its selections and the windows its history is kept for. Unknown market -> NotFound."""
    payload = _get(_content("/selectiontimeline/v1/metadata"), (("marketId", market_id),), "event_markets",
                   f"market {market_id}")
    return _expect(payload, "selections", f"market {market_id}")


def fetch_history_prices(selection_ids, window):
    """The prices of up to PRICES_PER_CALL selections over a window ("1D", "1W")."""
    params = (("selectionIds", ",".join(selection_ids[:PRICES_PER_CALL])), ("window", window), ("projection", "slim"))
    payload = _get(_content("/selectiontimeline/v1/prices"), params, "event_markets", "price history")
    if not isinstance(payload.get("selections"), dict):
        raise DraftkingsUpstreamError(f"price history answered no selections: {str(payload)[:120]!r}")
    return payload
