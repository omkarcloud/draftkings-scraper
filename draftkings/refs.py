"""Reference resolvers and link builders for /draftkings/*.

Every input is ONE param that takes the site's id or a link to its page:

    sport     a sport id (2), its slug (basketball) or a /sports/<slug> link
    league    a league id (42648), its slug (nba) or a /leagues/<sport>/<league> link
    event     an event id (35122501, or the GUID of a futures event) or an /event/<slug>/<id> link
    market    a market id (1_87504101)
    category / subcategory
              an id (487) or the name as the site writes it (Game Lines, game-lines)

A slug is resolved to its id by api.py against the site's own lists; the
resolvers here only read the value and say what form it has.
"""
import re
from urllib.parse import quote, unquote, urlsplit

SITE = "https://sportsbook.draftkings.com"
SITE_HOSTS = ("sportsbook.draftkings.com", "draftkings.com", "www.draftkings.com")

_ID_RE = re.compile(r"\d{1,12}")
_GUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)
_MARKET_RE = re.compile(r"[0-9A-Za-z_]{1,40}")
_SLUG_RE = re.compile(r"[a-z0-9][a-z0-9.\-]{0,79}")     # the site's own slugs have dots too (germany---1.bundesliga)
_SELECTION_RE = re.compile(r"[0-9A-Za-z_#\-]{1,120}")

MAX_BULK_EVENTS = 50        # one call answered 57 events of three leagues on 2026-12-03; 50 stays under what was tested


def slug(value):
    """'Game Lines' / 'Points O/U' / 'game-lines' -> 'game-lines' / 'points-o-u'; '' for nothing usable."""
    text = unquote(str(value or "")).strip().lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


def compact(value):
    """'Aussie Rules' / 'aussie-rules' -> 'aussierules' (how the site writes a sport's slug)."""
    return re.sub(r"[^a-z0-9]+", "", unquote(str(value or "")).lower())


def _site_path(value):
    """The path parts of a link to the site, or None when the value is not a link.
    A link to another site raises ValueError."""
    text = str(value or "").strip()
    if "://" not in text and not text.lower().startswith(SITE_HOSTS):
        return None
    parts = urlsplit(text if "://" in text else "https://" + text)
    if (parts.hostname or "").lower() not in SITE_HOSTS:
        raise ValueError("pass a sportsbook.draftkings.com link.")
    return [p for p in parts.path.split("/") if p]


def resolve_sport(value):
    """A sport id, a slug or a /sports/<slug> link -> the id as text, or the slug."""
    path = _site_path(value)
    if path is not None:
        if len(path) >= 2 and path[0] in ("sports", "leagues"):
            return compact(path[1])
        raise ValueError("pass a sport id, its name or a link such as "
                         f"{SITE}/sports/basketball.")
    text = str(value or "").strip()
    if _ID_RE.fullmatch(text):
        return text
    name = compact(text)
    if not name:
        raise ValueError("pass a sport id (2), its name (basketball) or its link.")
    return name


def resolve_league(value):
    """A league id, a slug or a /leagues/<sport>/<league> link -> the id as text,
    '<sport slug>/<league slug>' for a link, or the bare league slug."""
    path = _site_path(value)
    if path is not None:
        if len(path) >= 3 and path[0] == "leagues":
            return f"{compact(path[1])}/{unquote(path[2]).lower()}"
        raise ValueError("pass a league id or a link such as "
                         f"{SITE}/leagues/basketball/nba.")
    text = str(value or "").strip()
    if _ID_RE.fullmatch(text):
        return text
    if "/" in text:
        sport, _, league = text.strip("/").partition("/")
        if compact(sport) and league.strip():
            return f"{compact(sport)}/{unquote(league).strip().lower()}"
    name = unquote(text).strip().lower()
    if not _SLUG_RE.fullmatch(name):
        raise ValueError("pass a league id (42648), its slug (nba) or its link.")
    return name


def is_id(value):
    return bool(_ID_RE.fullmatch(str(value or "")))


def resolve_event(value):
    """An event id (numeric, or a GUID for a futures event) or an /event/<slug>/<id> link -> the id."""
    path = _site_path(value)
    text = str(value or "").strip()
    if path is not None:
        if len(path) >= 2 and path[0] == "event":
            text = path[-1]
        else:
            raise ValueError("pass an event id or a link such as "
                             f"{SITE}/event/was-wizards-%40-mia-heat/35122501.")
    if _ID_RE.fullmatch(text):
        return text
    if _GUID_RE.fullmatch(text):
        return text.lower()
    raise ValueError("pass an event id (35122501) or its link.")


def resolve_events(value):
    """'35122501, <link>, ...' -> the ids, in order, without repeats (at most MAX_BULK_EVENTS)."""
    items = [v for v in (p.strip() for p in str(value or "").split(",")) if v]
    if not items:
        raise ValueError("pass one or more event ids, separated by commas.")
    ids = []
    for item in items:
        event_id = resolve_event(item)
        if event_id not in ids:
            ids.append(event_id)
    if len(ids) > MAX_BULK_EVENTS:
        raise ValueError(f"at most {MAX_BULK_EVENTS} events in one call.")
    return ids


def resolve_market(value):
    """A market id as the site writes it ('1_87504101', '392278560')."""
    text = str(value or "").strip()
    if not _MARKET_RE.fullmatch(text):
        raise ValueError("pass a market id (1_87504101), as the `id` of a market in an events answer.")
    return text


def resolve_group(value):
    """A category or subcategory: its id as text, or the slug of its name."""
    text = str(value or "").strip()
    if _ID_RE.fullmatch(text):
        return text
    name = slug(text)
    if not name:
        raise ValueError("pass its id (487) or its name (Game Lines).")
    return name


def is_selection_id(value):
    return bool(_SELECTION_RE.fullmatch(str(value or "")))


# ---- links ---------------------------------------------------------------------------

def sport_link(sport_slug):
    return f"{SITE}/sports/{sport_slug}" if sport_slug else None


def league_link(sport_slug, league_slug):
    if not sport_slug or not league_slug:
        return None
    return f"{SITE}/leagues/{compact(sport_slug)}/{quote(unquote(str(league_slug)).lower(), safe='-')}"


def event_link(name, event_id, seo=None):
    """The event's page: /event/<slug>/<id>. The slug is the one the site
    gives when it gives one ('was-wizards-%40-mia-heat', 'nba-2026-27'; some
    answers carry the plain name there instead), else the name written the
    same way: lower case, a dash for a space or a slash, the rest encoded."""
    if not event_id:
        return None
    seo = str(seo or "")
    if seo and seo == seo.lower() and " " not in seo:
        return f"{SITE}/event/{quote(unquote(seo), safe='-')}/{event_id}"
    text = re.sub(r"[\s/]+", "-", str(name or "event").strip().lower()).strip("-") or "event"
    return f"{SITE}/event/{quote(text, safe='-')}/{event_id}"
