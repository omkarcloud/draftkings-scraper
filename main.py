"""Use the scraper straight from Python, no server needed.

    python main.py

Each call validates its params with the same schema the API uses (so the
defaults apply) and returns the same JSON the API does, except that a list
keeps its `pagination` block instead of next / previous links. The results
are written to output/*.json.
"""
import json
import os

from draftkings import api, schemas
from schema_fields import load_query

os.makedirs("output", exist_ok=True)


def run(schema_cls, impl, **params):
    data, error = load_query(schema_cls, {k: str(v) for k, v in params.items()})
    if error:
        raise ValueError(error)
    return impl(**data)


def save(name, data):
    path = os.path.join("output", name)
    with open(path, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"saved {path}")


if __name__ == "__main__":
    # the NBA's next games with moneyline, spread and total, and the share of bets and money on each price
    save("events_list.json", run(schemas.EventsListSchema, api.events_list, league='nba', subcategory='game'))

    # what DraftKings suggests as you type "lak": Lakers, Lake Bachar, ...
    save("search_suggestions.json", run(schemas.SuggestionsSchema, api.search_suggestions, query='lak'))

    # the Lakers' games and futures with their odds, plus the team itself
    save("events_search.json", run(schemas.EventsSearchSchema, api.events_search, query='lakers'))

    # every market of one event: here the World Cup 2030 winner odds of 55 teams
    save("events_markets.json", run(schemas.EventMarketsSchema, api.event_markets,
                                    event='1651b3d7-3075-4906-36aa-08ded845cbd3'))

    # a year of daily prices for every team in that winner market
    save("markets_history.json", run(schemas.MarketHistorySchema, api.market_history, market='352820195'))
