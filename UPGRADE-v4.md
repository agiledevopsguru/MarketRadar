# MarketRadar V4 — Phases 4, 5, 6 and 8

V4 retains the three earlier versions' news, sector alerts, fundamental
research and momentum watchlists. It adds technical analysis, breakout/volume
confirmation, hypothetical risk levels and market/sector context. No backtesting
(Phase 7), trading journal (Phase 9), brokerage order placement, cloud servers,
Docker, Gemini or other paid model APIs. Still Python standard library only.

## 1. Upgrade

Extract this ZIP into a new directory; back up the old version and private
.state/ data. If preserving old alerts and financial snapshots, stop all old
jobs first, then copy the previous .state/ into the new directory. Never copy a
secret into Git or an archive. No saved live quotes or credentials are included.

    cd MarketRadar
    python3 -m unittest discover -s tests -v

Existing V3 commands still work:

    python3 -m marketradar.cli digest
    python3 -m marketradar.daily report
    python3 -m marketradar.daily coverage

The report now includes an additional completed-session breadth/sector section.
You can view only the market/sector section without any token:

    python3 -m marketradar.daily sentiment

## 2. Connect authorized read-only data

Generate a new Upstox Analytics Token if the old one was shared, then enter the
secret locally (no echo, no shell-history token):

    read -rsp "New Upstox Analytics Token: " UPSTOX_ANALYTICS_TOKEN; echo
    export UPSTOX_ANALYTICS_TOKEN

During normal NSE cash market hours (09:15–15:30 IST weekdays), run:

    python3 -m marketradar.daily technical

The first valid breakout evaluation is possible after five complete candles,
09:40 IST or later. If a request finishes after a new candle closes but that
candle is missing, it is rejected as stale. Holidays, feed delays, missing
candles, lack of entitled data and rate limits can result in no valid setups.
Never use any previous-day substitutes as live setups.

For a specific company (still must pass the prefilter and all gates):

    python3 -m marketradar.daily technical --symbol BELRISE

By default the technical engine looks for bullish research scenarios. Optional
bearish breakdowns are research only, not instructions to short-sell.

    python3 -m marketradar.daily technical --direction both

To inspect a maximum of 30 prefiltered names, up to 10 displayed:

    python3 -m marketradar.daily technical --technical-budget 30 --top 10

The wide quote scan is across prior-liquid (default Rs 10 cr turnover) ordinary
NSE equities only. This intentionally omits previously illiquid names, ETFs,
SME, debt and BSE-only stocks. It uses the full fresh sample for breadth and
a bounded shortlist of 20 candidates by default, not candle queries for every
listed company. The hard budget limit is 40; requests are paced and stop after
a provider authentication/rate-limit failure.

## 3. Phase 4: technical indicators

Intraday: EMA9/EMA21, Wilder RSI14, Wilder ATR14, approximate candle-based
session VWAP. The 5-minute indicators are initialized using the previous
verified full regular trading session, then today's complete bars. VWAP
resets daily and uses (high+low+close)/3 times volume; it is not tick-exact.
Provider candles are normalized chronologically, deduplicated and validated.
The scanner rejects missing, non-contiguous current-session candles,
old trades, previous-close mismatches and incomplete historical baselines.

Optional daily chart context on the existing fundamental swing/delivery list:

    python3 -m marketradar.daily report --refresh --swing-technical --budget 12

It requests up to 120 calendar days of daily candles for up to 10 otherwise
qualified names; needs at least 50 completed bars with the last session
and close matching the official Bhavcopy. Displays EMA20/50, daily RSI14,
ATR14 and trend, without turning a quality score into a quote forecast.
No daily chart data = explicit not verified.

## 4. Phase 5: confirmed breakout research

For a bullish setup, require a completed 5-minute close above both the
15-minute opening range high and the high of the previous up-to-6 bars,
EMA9 > EMA21, close > approximate session VWAP, RSI14 between 50 and 78,
and breakout-candle volume >= 1.5x median volume for the SAME 5-minute
time slot in at least 3 verified previous sessions (maximum 5).

Bearish conditions reverse trend and range, with RSI from 22 to 50.
The scan rejects recent negative cached filings, moves of 8% or more in
either direction, missing or wide (>0.30%) bid/ask spreads, invalid
price bands, a stale follow-up quote (>3 minutes), or a quote outside the
model breakout zone. Strict gating intentionally may return zero names.
Prefilter and scores are transparent heuristics, not calibrated probabilities.
Corporate-action distortions remain possible even when close checks pass.

## 5. Phase 6: hypothetical entry and risk geometry

Shows the refreshed quote as the **hypothetical reference entry**, model
invalidation beyond the breakout or breakout-candle extreme with an ATR
buffer, plus 1R and 2R arithmetic targets. Rejects extended quotes or model
stop distances outside 0.25%–2%. Price band checks avoid printing levels
beyond provider-reported circuits. 1R/2R levels are gross mathematical
scenarios, not expected prices or fills. Prices displayed to 2 decimals;
verify instrument tick size and live market manually.

No default position size or profit target. If desired, you can supply your
own hypothetical cash capital and gross risk budget, in rupees:

    python3 -m marketradar.daily technical --capital 10000 --risk-budget 50

Illustrative inputs only; not a suggested amount. The calculator uses
min(floor(capital / reference price), floor(risk budget / risk per share)).
It may return zero shares. No leverage or brokerage order API is used.
Gross model loss is not a maximum real loss; stops can slip or fail, gaps and
charges can increase losses. No guaranteed Rs 150/day or daily target is built in.

## 6. Phase 8: market/sector context

The Market & Sector Context section shows advancing, declining and flat names,
median percentage move, and actual quote/roster coverage. Live context uses
fresh quotes for the broader prior-liquid NSE sample, not only technical
candidates. Completed-session context uses official final Bhavcopy. This is an
equal-weight sample, **not** Nifty/Sensex index performance. A direction is
labeled only if at least 60% of the sample is covered and minimum sample
sizes are met (30 overall, 5 sector). A group is advancing/declining when
>=60% of covered names move in that direction, excluding tiny +/-0.05% moves.

Sector mapping is partial (seed plus available Nifty 500/Microcap 250 rosters).
Unknown sector equities remain in market breadth but not named sector groups.
The digest explicitly displays mapped counts. Cached qualifying filing tags
over 96 hours are shown as potentially positive, negative or review: this is
not broad news/social sentiment or a macroeconomic forecast. If there is no
cached filing data, tone is unknown, not neutral. Market/sector context is
shown alongside setups and does not imply that a strong sector will rise.

## 7. Telegram and private scheduling

Preview before sending. Use the same local secrets TELEGRAM_BOT_TOKEN and
TELEGRAM_CHAT_ID. Only your personal private chat:

    python3 -m marketradar.daily technical --send
    python3 -m marketradar.daily report --refresh --swing-technical --send

V3 weekday schedules remain available via ENABLE_DAILY_INTELLIGENCE=true
(private GitHub repository settings). Add ENABLE_TECHNICAL_WATCHLIST=true
for optional 09:50 and 13:05 IST snapshots. ENABLE_LIVE_WATCHLIST=true
separately enables the older 09:35 momentum snapshot. Morning report will
request daily-chart context if the token is present. No scheduled actions are
installed automatically on your computer. GitHub can delay jobs; no technical
scan outside market hours. Never commit, publish, or share private market data
or bearer secrets; respect provider personal-use terms. Put newly generated
tokens only in environment variables or private repository Actions secrets.

## 8. Verification and limits

All V3 tests plus V4 unit tests verify indicator formulas, a synthetic
confirmed breakout fixture, volume/time/corporate-action/quote safeguards,
model risk arithmetic, API path allowlisting, daily completed-bar context,
and sampled sector breadth. These are software correctness tests, not a
profitability test or a historical trading simulation. No trading journal
or backtesting was added by request. Provider data availability and full
live/Telegram integration require verification with a new, private token.
The official NSE daily scan works without a token.

Data sources:
- https://upstox.com/developer/api-documentation/v3/get-intra-day-candle-data/
- https://upstox.com/developer/api-documentation/v3/get-historical-candle-data/
- https://upstox.com/developer/api-documentation/get-full-market-quote/
- https://www.nseindia.com/all-reports

No model predicts profitability. Treat all outputs as research, not orders.
