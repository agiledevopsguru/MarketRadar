# V4.2 — Telegram presentation upgrade

This release builds directly on the locally validated V4.1 code. It changes
only message presentation and the Telegram transport envelope. Existing news
classification, event IDs, deduplication, market selection, Upstox requests,
fundamental quality criteria, technical breakouts, risk calculations and
GitHub schedules remain unchanged. No database migration or new dependencies.

## Upgrade

Stop any older scheduled jobs before extracting the new release. Back up the
old project, then copy its .state directory into the new project if you want
to retain cached financial snapshots and sent-news history. Do not run both
old and new schedulers and do not commit .state or credentials.

    cd MarketRadar
    python3 -m unittest discover -s tests -q

Same shell environment variables as before:
TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, UPSTOX_ANALYTICS_TOKEN. Do not need a new
Telegram bot or broker token for the layout change.

## Preview without any real market data

    python3 -m marketradar.ui_preview

This produces six terminal previews of all layouts using clearly labelled
fictional data. The RELIANCE public chart link is used to make a URL button
testable, but all demo numbers are mock values, not Reliance's actual metrics.

    python3 -m marketradar.ui_preview --send

Only this explicit send flag sends the preview to your configured private
Telegram chat. It uses the same existing bot credentials, no Upstox token,
no market data, no database changes and does not mark any real news delivered.
Run it from your current terminal where Telegram credentials are set.

## Layout

- News: consistent sentiment colors, sector headings, short filing excerpt,
  high/medium relevance, explicit stated order amount when verified,
  date/source and filing/index button; chart link when mapped and supported.
  A secondary exchange link is retained. Sources without a direct filing
  are explicitly labelled. The complete fetch audit remains in the terminal.
- Live technical: ranked ticker and sector, review score, timestamped quote,
  completed five-minute candle, matched-time relative volume, RSI/EMA/ATR/VWAP,
  narrow monospace table of hypothetical reference, invalidation, 1R and 2R,
  gross risk, and a chart/filing link where available. Full prefilter audit
  stays in the terminal; a concise filter summary is shown when no setups exist.
- Prior-session momentum and live momentum are separate and explicitly dated.
- Swing/long-term research: quality score, annual data, returns and valuation
  reasons, optional daily chart indicators, risks and source retrieval date.
  Complete authenticated source URLs are retained in the terminal; Telegram
  uses concise provenance text rather than displaying long raw API URLs.
- Market breadth: advancing/declining/flat/coverage table, top and bottom
  covered sectors, mapped coverage and cached filing tone.

Pages are bounded conservatively below Telegram's message-length limit.
Each page has its own context, page number and action rows (at most two buttons
per research item); news is marked sent only when that page's send succeeds.
HTML escapes untrusted feed text; only valid HTTPS URLs are used as buttons.
Buttons open public chart/quote overview pages or filing/index links. Not every
ticker has an externally accessible chart; unsupported ticker patterns have
no chart button. Buttons do not place orders or require a callback process.
Telegram is a message app, not a full arbitrary-layout dashboard; stacked cards
and narrow tables avoid small-screen horizontal scrolling.

## Real reports: same existing commands

    python3 -m marketradar.cli collect
    python3 -m marketradar.cli digest --send
    python3 -m marketradar.daily technical --technical-budget 40 --send
    python3 -m marketradar.daily report --swing-technical --send
    python3 -m marketradar.daily sentiment --send

Technical and live momentum commands require normal market hours; the synthetic
UI preview works even when the exchange is closed. No exchanges or markets
have been queried by the preview. Keep the research-only interpretation:
scores are heuristics and hypothetical risk levels are not executable orders.

## Verification

56 unit tests passed, including the original 50 V4.1 tests, native HTML
escaping, URL safety, exact delivery IDs, pagination, preview layout, and
mocked Telegram sendMessage payloads. All six offline preview layouts were
rendered successfully. Actual appearance and delivery on the user's Telegram
app still need confirmation using --send and private bot credentials.
