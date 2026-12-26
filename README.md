# 🚀 DraftKings Scraper

DraftKings Scraper is a **free and open-source** scraper that gets you **unlimited** detailed DraftKings data for free.

## ✨ What Can I Get?

- 🏈 **Odds for 247 leagues across 24 sports** — moneyline, spread and total for every NFL, NBA, MLB, NHL and college game, in American, decimal and fractional odds
- 📊 **Betting splits on every game's main lines** — the share of bets and the share of money on each side of the moneyline, spread and total
- 🎯 **162 markets on a single NBA game** — player props, quarters, halves, alternate lines, plus live odds, score and clock for every game in play
- 📈 **A full year of line movement** — daily prices for the past year, every 5 minutes over the last day, plus DraftKings' ready-made parlays with their bet counts

## 🏀 Example: A Full DraftKings Game

```json
{
  "league": { "id": "42648", "name": "NBA", "slug": "nba", "link": "https://sportsbook.draftkings.com/leagues/basketball/nba" },
  "category": { "id": "487", "name": "Game Lines" },
  "subcategory": { "id": "4511", "name": "Game" },
  "events": [
    {
      "id": "35102241",
      "name": "PHI 76ers @ ATL Hawks",
      "link": "https://sportsbook.draftkings.com/event/phi-76ers-%40-atl-hawks/35102241",
      "start_time": "2026-12-05T00:10:00Z",
      "status": "not_started",
      "teams": [
        { "id": "32947", "name": "PHI 76ers", "short_name": "PHI", "role": "away" },
        { "id": "32892", "name": "ATL Hawks", "short_name": "ATL", "role": "home" }
      ],
      "markets": [
        { "name": "Moneyline", "selections": [
          { "label": "PHI 76ers", "odds": { "american": -117, "decimal": 1.85, "implied_probability": 53 }, "bet_percent": 81, "handle_percent": 82 },
          { "label": "ATL Hawks", "odds": { "american": -101, "decimal": 1.99, "implied_probability": 50 }, "bet_percent": 19, "handle_percent": 18 }
        ] },
        { "name": "Spread", "selections": [
          { "label": "PHI 76ers", "odds": { "american": -110, "decimal": 1.9 }, "line": -1.5, "bet_percent": 73, "handle_percent": 42 },
          { "label": "ATL Hawks", "odds": { "american": -110, "decimal": 1.9 }, "line": 1.5, "bet_percent": 27, "handle_percent": 58 }
        ] },
        { "name": "Total", "selections": [
          { "label": "Over", "odds": { "american": -115, "decimal": 1.86 }, "line": 226.5, "bet_percent": 55, "handle_percent": 40 },
          { "label": "Under", "odds": { "american": -105, "decimal": 1.95 }, "line": 226.5, "bet_percent": 45, "handle_percent": 60 }
        ] }
      ]
    }
  ]
}
```

*Trimmed for readability.*

## 🚀 Unlimited Free DraftKings Data — Get It in 60 Seconds

1️⃣ Clone and install:
```bash
git clone https://github.com/omkarcloud/draftkings-scraper
cd draftkings-scraper
python -m pip install -r requirements.txt
```

2️⃣ Start the API:
```bash
python run.py
```

DraftKings answers your own connection in the US, Canada and the UK. Anywhere else, set `DRAFTKINGS_PROXY=http://user:pass@host:port` to a US residential proxy and keep going.

3️⃣ Get your first data:
```bash
curl "http://localhost:8000/events/list?league=nba"
```

```json
{
  "league": { "id": "42648", "name": "NBA", "slug": "nba", "link": "https://sportsbook.draftkings.com/leagues/basketball/nba" },
  "subcategory": { "id": "4511", "name": "Game" },
  "events": [
    {
      "id": "35102241",
      "name": "PHI 76ers @ ATL Hawks",
      "start_time": "2026-12-05T00:10:00Z",
      "status": "not_started",
      "markets": [
        { "name": "Moneyline", "selections": [
          { "label": "PHI 76ers", "odds": { "american": -117, "decimal": 1.85 } },
          { "label": "ATL Hawks", "odds": { "american": -101, "decimal": 1.99 } }
        ] },
        { "name": "Total", "selections": [
          { "label": "Over", "odds": { "american": -115 }, "line": 226.5 },
          { "label": "Under", "odds": { "american": -105 }, "line": 226.5 }
        ] }
      ]
    }
  ]
}
```

All 13 endpoints are now live at `http://localhost:8000`.

## 📚 Endpoints

13 endpoints cover everything you need.

| Endpoint | Path | Returns |
|---|---|---|
| League Odds | `/events/list` | A league's games with every main line and its betting splits |
| Search Suggestions / Search Events | `/search/suggestions`, `/events/search` | Autocomplete, then games, futures, teams and players with odds |
| Event Details / Event Markets | `/events/details`, `/events/markets` | One event's score and menu, and every one of its markets |
| Bulk Event Odds | `/events/odds` | Main lines and splits of up to 50 events in one call |
| Live Events | `/events/live` | Every game in play with score, clock and live odds |
| Parlays | `/events/parlays` | DraftKings' ready-made parlays with legs, odds and bet counts |
| Odds History | `/markets/history` | Line movement for every selection, every 5 minutes to daily |
| Sports / Leagues / League Details | `/sports/list`, `/leagues/list`, `/leagues/details` | 24 sports, 247 leagues and each league's bet menu |
| Trending Searches | `/search/trending` | What bettors search for on DraftKings right now |


## 🔍 Exploring Parameters

The same API is hosted on Omkar Cloud, and its playground is the easiest place to try parameters and see raw responses. Once a request looks right, run it locally for **unlimited free** data.

1. [Try the endpoints in the playground](https://www.omkar.cloud/tools/draftkings-scraper/playground?utm_source=github&utm_medium=readme&utm_campaign=draftkings-scraper&utm_content=exploring-parameters). Every parameter is pre-filled, so you see real data in one click. No sign-up needed.
2. [Sign up free](https://www.omkar.cloud/auth/sign-up?redirect=/tools/draftkings-scraper/playground&utm_source=github&utm_medium=readme&utm_campaign=draftkings-scraper&utm_content=exploring-parameters-sign-up) for 1,000 calls every month, no credit card.
3. Open the **Code** tab, copy the code, replace `https://draftkings-scraper.omkar.cloud` with `http://localhost:8000` and drop the `API-Key` header. It now runs against your local API.

```python
import requests

# copied from the playground, host swapped for the local API
response = requests.get(
    "http://localhost:8000/events/list",
    params={"league": "nba"},
)
print(response.json())
```

## 💬 Have Questions? We Have Answers.

You're a developer — we know how hard completing a project can be. So we offer full support: just message us and we'll reply ✅ with a solution within 1 working day.

[![Message Us on WhatsApp about DraftKings Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/whatsapp-us.png)](https://www.omkar.cloud/l/draftkings-scraper-github-whatsapp)

[![Ask Us by Email about DraftKings Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/ask-on-email.png)](mailto:happy.to.help@omkar.cloud?subject=Help%20with%20DraftKings%20Scraper%20API&body=I%20need%20help%20using%20the%20DraftKings%20Scraper%20API.)

## ⚡ Popular Scrapers by Omkar Cloud

- [**Google Maps Scraper (3,100+ GitHub Stars)**](https://github.com/omkarcloud/google-maps-scraper) — type "dentists in New York", get every business as a ready-to-call lead list: phones, emails, websites & reviews. Up to 100K free leads/month.
- [**G2 Scraper**](https://www.omkar.cloud/tools/g2-scraper) — G2 product details, ratings & AI-found contacts
- [**Website Email Contact Scraper**](https://www.omkar.cloud/tools/website-email-contact-scraper) — emails, phones & socials from any website
- [**AliExpress Scraper**](https://www.omkar.cloud/tools/aliexpress-scraper-api) — live product details, SKU variants, stock & shipping
- [**Booking Scraper**](https://www.omkar.cloud/tools/booking-scraper) — Booking.com hotels: prices, ratings, rooms & amenities
- [**Etsy Scraper**](https://www.omkar.cloud/tools/etsy-scraper) — Etsy products: prices, discounts, shops & variations

## ⭐ Love It? [Star It ⭐!](https://github.com/omkarcloud/draftkings-scraper)

Star the repo ⭐ and become my star hero!

It's just 1 click, but it means the world to me.

[![Star us on GitHub](https://raw.githubusercontent.com/omkarcloud/google-maps-scraper/master/screenshots/star-us.png)](https://github.com/omkarcloud/draftkings-scraper)
