# MarketRadar Phase 3 — Daily Intelligence

Your existing market-news radar continues to work unchanged. Phase 3 adds
independent research lists: **up to 10 intraday names** and **up to 10
swing/delivery/long-term names**, plus an optional live intraday follow-up.
A company can appear on both lists for distinct reasons. Never fills a list
with guessed data. No automatic orders, AI keys, AWS, Docker, or paid LLMs.

## Upgrade safely

Back up your existing MarketRadar directory and its private .state directory.
Extract this archive into a new directory. If you want to preserve existing news
history, copy .state from the old directory into the new MarketRadar directory
after stopping existing jobs. Do not overwrite an active or newer state.
Do not copy any credential into the archive or Git. Keep the project private.

    cd MarketRadar
    python3 -m unittest discover -s tests -v
    python3 -m marketradar.daily report

This works without a broker token. It uses official NSE final UDiFF Bhavcopy
for six completed sessions and scans the ordinary NSE equity universe, not all
BSE-listed, SME, ETF or debt securities. During trading hours it uses previous
completed sessions only. Holidays, missing files, and data delays are reported.
The pre-session intraday watchlist is not a live signal. It ranks move,
relative daily volume, traded value and position within the previous range.
The large-move and corporate-action flags require manual verification.

## Enable financial research and live quotes

Generate a fresh **Upstox Analytics Token**, not a trading session access token.
The token is secret even though read-only; rotate any token that was shared.
Set it in the current shell without putting it in a command argument or file:

    read -rsp "New Upstox Analytics Token: " UPSTOX_ANALYTICS_TOKEN; echo
    export UPSTOX_ANALYTICS_TOKEN

Test one company:

    python3 -m marketradar.daily refresh --symbol BELRISE --budget 1
    python3 -m marketradar.daily coverage

Run both watchlists:

    python3 -m marketradar.daily report --refresh --budget 12

During actual trading hours (09:15–15:30 IST weekdays, excluding holidays):

    python3 -m marketradar.daily live

Live ranks quotes for securities meeting the previous completed day's liquidity
threshold. It requires an actual recent same-date last trade, compares the
quote's previous close with the official completed-session close, then screens
observed move, estimated rupee traded value and range position. It does not
claim relative intraday volume (which needs historical intraday baselines).
Coverage and timestamps are printed. No stale substitutes. The optional live
adapter is unit-tested; end-to-end use with your newly rotated token is required
to validate the current provider response and entitlement.

News is refreshed separately using the existing V2 commands:

    python3 -m marketradar.cli digest
    python3 -m marketradar.daily report --refresh --budget 12 --send
    python3 -m marketradar.daily live --send

Telegram requires the same TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID environment
variables as Version 2. Only deliver to your personal account/chat. Preview
locally first. Without --send, nothing is sent.

## Fundamental data and scoring

Upstox's GET-only fundamentals endpoints provide consolidated annual and
quarterly income statements, cash flow, balance-sheet history and key ratios.
The adapter checks units, date alignment and missing fields. Corporate-sector
quality includes growth, returns (ROE/ROCE), financial health, operating cash
flow, relative valuation and available comparable quarterly results. Total
liabilities/assets is explicitly a proxy, not debt/equity. Financial companies
use a separate model; missing GNPA, capital adequacy or other necessary fields
makes them ineligible. A verified normalized CSV can supplement the API.

- Up to 10 ranked research candidates; quality and daily relevance scores
  are independent heuristics, not probabilities or backtested alpha.
- Recent matching official filings and high prior-day momentum can raise daily
  relevance only if the fundamental evidence and quality gates pass.
- Missing, stale, negative-event, illiquid and incomplete candidates are
  excluded rather than invented. Source retrieval and annual period are shown.
- Full governance, corporate actions, peer comparability and valuation history
  are not yet researched comprehensively. A shortlist is a starting point,
  not a trade recommendation or buy/sell signal.
- This integrates authorized data, not a scraper for proprietary subscriptions.
  Upstox data is subject to personal/private-use terms. Do not redistribute or
  post results or cached data publicly without appropriate permission.

### Build coverage gradually

Each company takes 5–6 calls. Refresh prioritizes recent catalysts/liquid active
names and rotates the remaining slots through the wider NSE universe. Default
12 companies per refresh; maximum 80, with conservative request pacing,
three workers, auth/HTTP 429 stop and cooldown. Snapshots refresh after 7 days
and rank only while within 14 days of retrieval plus statement-age checks.
All ~2,450 companies cannot be promised daily on free endpoints; coverage
depends on permitted provider rate limits, available responses and refresh
frequency. Keep the actual coverage denominator visible; check it with coverage.

    python3 -m marketradar.daily refresh --budget 12
    python3 -m marketradar.daily coverage

Supply verified manual consolidated metrics using the empty header-only
config/fundamentals.csv (fill exact ISIN, periods, ISO timestamps with timezone,
source URLs, rupee crore values, % ratios or times as named). Blank means unknown.

    python3 -m marketradar.daily import-csv --csv config/fundamentals.csv

## Private, optional GitHub Actions

Existing V2 workflows still run when enabled. In a **private** repository,
add your fresh token as the repository Actions secret UPSTOX_ANALYTICS_TOKEN,
plus TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID if sending personally. No credentials
in repository files, logs, or code. Enable repository variable
ENABLE_DAILY_INTELLIGENCE=true to opt in to weekday 08:40 IST watchlists
and bounded background refreshes at 10:40, 13:40 and 16:40 IST. Optionally set
ENABLE_LIVE_WATCHLIST=true for a 09:35 IST live check. Schedules are UTC in YAML;
GitHub may delay jobs, and the live check will not run outside market hours.
The scheduled refresh budget is intentionally 8 per run. For faster coverage
use controlled local refreshes that comply with provider limits. GitHub
Actions/cache is not a durable database; keep local backups. In settings,
ensure no public access to logs/cache/data. Run manually first using workflow
dispatch; delivery is off by default for manual runs.

## Source documentation

- Upstox Analytics Token: https://upstox.com/developer/api-documentation/analytics-token/
- Upstox developer docs: https://upstox.com/developer/api-documentation/
- NSE daily official reports: https://www.nseindia.com/all-reports
- NSE integrated filing RSS: https://nsearchives.nseindia.com/content/RSS/Integrated_Filing_Financials.xml

## Verification

The completed-session scan was checked with actual official NSE records for
Dec 14–21, 2026. The read-only fundamentals endpoints were checked for BELRISE.
The test suite includes missing values, time freshness, scoring, separation
of sectors, prior-session baseline logic and API allowlisting. The included
archive contains no user credentials, cached provider responses, or live
market snapshots. Full live-feed integration and Telegram delivery need testing
on your own machine using your freshly generated secret.
