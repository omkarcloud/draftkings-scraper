"""Cache TTL per /draftkings/* surface (cache.py, keyed on the validated
params). Prices move by the minute before a game and by the second during
one, so a board is kept only long enough to absorb a burst of the same call.
"""
from datetime import timedelta

# events/list, events/markets, events/odds: a board of prices; the page itself
# refreshes them over a socket, a caller polling a league gets a fresh one twice a minute
ODDS_CACHE = timedelta(seconds=30)
# events/live: scores, clocks and live prices
LIVE_CACHE = timedelta(seconds=10)
# events/details: the event's own record (status, score, start time)
EVENT_CACHE = timedelta(seconds=30)
# the menu of a league or an event (its categories and subcategories), which
# leagues/details returns and events/list / events/markets check a name against:
# it changes when the site opens or closes a market group, a few times a day
MENU_CACHE = timedelta(minutes=10)
# sports/list, leagues/list and the slug -> id lookups: the catalogue of
# sports and leagues follows the seasons
CATALOGUE_CACHE = timedelta(hours=6)
# events/search: results carry prices
SEARCH_CACHE = timedelta(seconds=60)
# search/suggestions: names of teams, players and leagues
SUGGESTIONS_CACHE = timedelta(hours=6)
# search/trending: what the site promotes in its search box today
TRENDING_CACHE = timedelta(minutes=30)
# events/parlays: ready-made parlays with a price and a bet count
PARLAYS_CACHE = timedelta(seconds=60)
# markets/history: hourly points over a day or a week
HISTORY_CACHE = timedelta(minutes=5)
