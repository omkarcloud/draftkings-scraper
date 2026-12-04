"""Configuration for the Draftkings Scraper. Everything can be set with an environment
variable; the defaults work out of the box.

    PORT               port the API listens on (default 8000)
    DRAFTKINGS_PROXY   proxy URL for every request, e.g. http://user:pass@host:port
                       (default: none, requests go out from your own connection).
                       DraftKings answers your own connection in the US, Canada and
                       the UK. Anywhere else, set this to a US residential proxy.
    CACHE              0 fetches anew on every call (default 1: an answer is kept in memory for
                       a while)

Everything else below is a plain constant with a working default.
"""
import os

PORT = int(os.environ.get("PORT", "8000"))

DRAFTKINGS_PROXY = os.environ.get("DRAFTKINGS_PROXY") or None


# ---- what the code reads off config: defaults for a direct run ----
CACHE_ENABLED = os.environ.get("CACHE", "1").lower() not in ("0", "false", "no", "off")   # answers kept in memory for a while (cache.py)
DRAFTKINGS_CLIENT_VERSION = '2648.4.1'
DRAFTKINGS_EXIT = DRAFTKINGS_PROXY      # the exit every session leaves through: your proxy, or direct
DRAFTKINGS_SHOW_PROVIDER_IDS = False
DRAFTKINGS_SHOW_UNSHOWN_ODDS = True
DRAFTKINGS_SITE = 'US-NJ-SB'
MAX_RETRIES = 3
RETRY_BACKOFF = 2
