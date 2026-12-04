"""Marshmallow request schemas for every /draftkings/* route.

ONE param per input, never a sibling id / link pair:

    sport        a sport id (2), its name (basketball) or a /sports/<name> link
    league       a league id (42648), its slug (nba) or a /leagues/<sport>/<league> link
    event        an event id (35122501, or the GUID of a futures event) or an /event/... link
    events       up to 50 of those, separated by commas
    league | event   /events/parlays takes one of the two: a league's next games, or one game
    market       a market id (1_87504101)
    category     a category of the league's or event's menu: its id (487) or its name (Game Lines)
    subcategory  a subcategory of that menu: its id (4511) or its name (Game)

A slug, a name, a category and a subcategory are checked against the site's
own lists by api.py: one the site does not have is a 404 (a league, a
sport) or a 400 naming the param (a category, a subcategory), never a
silently unfiltered answer.
"""
from marshmallow import ValidationError, validates_schema

from draftkings import refs
from schema_fields import BaseSchema, ChoiceField, QueryField, RefField

# The windows the site's price history answers on any market (2026-12-04): its chart offers
# 1D and 1W on a game, 1D, 1W, 1M and ALL on a futures market; 3M and 1Y are refused.
WINDOWS = {"1d": "1D", "1w": "1W", "1m": "1M", "all": "ALL"}


class SportRefField(RefField):
    resolver = staticmethod(refs.resolve_sport)


class LeagueRefField(RefField):
    resolver = staticmethod(refs.resolve_league)


class EventRefField(RefField):
    resolver = staticmethod(refs.resolve_event)


class EventsRefField(RefField):
    resolver = staticmethod(refs.resolve_events)


class MarketRefField(RefField):
    resolver = staticmethod(refs.resolve_market)


class GroupRefField(RefField):
    resolver = staticmethod(refs.resolve_group)


class EmptySchema(BaseSchema):
    pass


class LeaguesListSchema(BaseSchema):
    sport = SportRefField(required=False, load_default=None, metadata={
        "description": "sport id (2), name (basketball) or a sportsbook.draftkings.com/sports/... link; "
                       "left out, the leagues the site features"})


class LeagueSchema(BaseSchema):
    league = LeagueRefField(metadata={
        "description": "league id (42648), slug (nba) or a sportsbook.draftkings.com/leagues/... link"})


class EventsListSchema(LeagueSchema):
    category = GroupRefField(required=False, load_default=None, metadata={
        "description": "a category of the league's menu, by id (487) or name (Game Lines); "
                       "left out, the league's main lines"})
    subcategory = GroupRefField(required=False, load_default=None, metadata={
        "description": "a subcategory of the league's menu, by id (4511) or name (Alternate Spread); "
                       "its answer also carries the share of bets and money on each selection"})


class EventSchema(BaseSchema):
    event = EventRefField(metadata={
        "description": "event id (35122501) or a sportsbook.draftkings.com/event/... link"})


class EventMarketsSchema(EventSchema):
    category = GroupRefField(required=False, load_default=None, metadata={
        "description": "a category of the event's menu, by id (487) or name (Game Lines); "
                       "left out, the site's popular set"})
    subcategory = GroupRefField(required=False, load_default=None, metadata={
        "description": "a subcategory of the event's menu, by id (4511) or name (Game); "
                       "its answer also carries the share of bets and money on each selection"})


class EventParlaysSchema(BaseSchema):
    league = LeagueRefField(required=False, load_default=None, metadata={
        "description": "league id (42648), slug (nba) or a sportsbook.draftkings.com/leagues/... link: "
                       "the parlays of its next games"})
    event = EventRefField(required=False, load_default=None, metadata={
        "description": "event id (35122501) or a sportsbook.draftkings.com/event/... link: the parlays of one game"})

    @validates_schema
    def _league_or_event(self, data, **kwargs):
        if data.get("league") is None and data.get("event") is None:
            raise ValidationError("pass `league` (a league's next games) or `event` (one game).", "league")
        if data.get("league") is not None and data.get("event") is not None:
            raise ValidationError("pass `league` or `event`, not both.", "league")


class EventsOddsSchema(BaseSchema):
    events = EventsRefField(metadata={
        "description": f"up to {refs.MAX_BULK_EVENTS} event ids or event links, separated by commas"})


class EventsLiveSchema(BaseSchema):
    sport = SportRefField(required=False, load_default=None, metadata={
        "description": "sport id (2), name (basketball) or a sportsbook.draftkings.com/sports/... link; "
                       "left out, the live games of every sport"})


class EventsSearchSchema(BaseSchema):
    query = QueryField(max_length=100, metadata={"description": "a team, a player, a league or an event"})
    sport = SportRefField(required=False, load_default=None, metadata={
        "description": "only the results of one sport: its id (2), name (basketball) or link"})


class SuggestionsSchema(BaseSchema):
    query = QueryField(max_length=100, metadata={"description": "the start of a search"})


class MarketHistorySchema(BaseSchema):
    market = MarketRefField(metadata={
        "description": "market id (1_87504101), the `id` of a market in an events answer"})
    window = ChoiceField(WINDOWS, metadata={
        "description": "how far back: 1d (a day), 1w (a week), 1m (a month) or all (since the market opened); "
                       "left out, the market's own default (1w on a game, all on a futures market)"})
