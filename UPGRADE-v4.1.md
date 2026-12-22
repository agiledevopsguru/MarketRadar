# V4.1 — quality corrections after the 22 Dec 2026 local integration test

Keep V4 as a backup. Extract this archive into a new folder. If the old
program/schedules are stopped, copy the old .state/ directory into the new
MarketRadar directory to retain historical cache and delivery state. No
credentials are in this archive; use your existing private environment
variables. Do not run old and new scheduled jobs concurrently.

    cd MarketRadar
    python3 -m unittest discover -s tests -q

## What was wrong

- V4 calculated current move using Upstox V2 OHLC.close as previous-day close.
  The user's live result had 214 accepted quotes of 776 and all 214 appeared
  flat. The fully confirmed underlying provider response is not available
  in the logs, so this is a probable cause, not proof of the raw response.
  V4.1 uses Upstox V3 full market quotes, explicitly reads prev_close_price,
  or derives it from documented net_change when the field is absent.
  It cross-checks against NSE official last completed close and excludes
  mismatches. It never treats OHLC.close as previous-day close. A large,
  nearly uniformly flat sample is withheld as suspicious. Quote audit and
  prefilter rejection counts now appear in technical reports. The technical
  command exits nonzero for inadequate/suspect overall quote coverage.
- V4 captured the validation clock before refreshing fundamentals. Fresh
  snapshots could appear to be from the future relative to command startup.
  V4.1 validates after refresh and distinguishes timestamp/period failures.
- Default refresh now targets prior-liquid NSE ordinary equities rather
  than alphabetically rotating through illiquid securities that would fail
  the screen. Explicit --symbol is still available for a selected company.
- Default fundamental quality screen is deliberately stricter:
  positive annual revenue/profit growth, nonfinancial ROE >=12%, ROCE >=15%,
  company P/E <=1.5x sector P/E, explicit debt/equity <=1.5 if available,
  quality score >=70. Missing verified debt data is flagged, not invented.
  These are configurable-in-code heuristic research filters, not a universal
  valuation framework or signals. Financial companies have their separate
  evidence requirements. No forced ten picks.
- Morning prior-session research is explicitly not current-session data.
  The bullish watchlist considers positive 0.5–<8% observed prior moves and
  relative volume >=1.2x; large prior moves are separate context, not ranked
  entries. A negative mover no longer boosts the bullish quality shortlist.
- NSE subject taxonomy no longer triggers alerts without substantive filing
  text. Routine allotments, shareholder takeover regulation disclosures and
  generic integrated/revised financial filings are suppressed from the default
  news digest. Negated "no adverse observation" is not treated as adverse.
  Cross-exchange matching and limited PDF/XBRL companion merging reduce copies;
  the dedup window is 30 minutes for matched notices, not arbitrary company
  grouping. Some duplicates and unmapped sectors remain possible.
  Default digest is 12 concise items, with source link and explicit stated
  order value where available. Nominal order size influences attention; it
  is not a revenue or profitability impact estimate. Existing pending news
  is re-screened without deleting delivered history.
- No AWS, Docker, Gemini, backtest or trading journal was added.

## Validate BEFORE scheduling

The local quote diagnostic prints market-data fields only, not secrets:

    python3 -m marketradar.daily quote-check --symbol BELRISE --symbol RELIANCE --symbol INFY

Run during the regular NSE session and check values against the broker UI.
Look for sensible LTP, official prior close, prev_close_price and unequal
positive/negative observed returns where the market is actually moving.
The raw V3 provider response still must be verified on the user's account.
If the provider rejects V3, returns incomplete or stale responses, do not
loosen validation and assume it is trading data.

    python3 -m marketradar.daily technical

Check quote coverage, quote audit, prefilter exclusions, candle budget
inspected and confirmed. A zero *confirmed* result can be normal; a zero
prefilter result with suspicious quote data is not confirmation that no
opportunities exist. Never force a setup.

    python3 -m marketradar.cli digest --limit 12
    python3 -m marketradar.daily report --refresh --swing-technical --budget 40

The latter requests up to 40 fresh snapshots (5–6 GET requests per company);
allow time and observe provider quota/HTTP429. With a small starting cache,
the number passing the stricter fund screen can be below ten or zero.
The list reflects accessible verified data, not broad market rankings.

During the 22 December 2026 exchange-feed check, the corrected initial
news filter matched 24 notices and kept 19 distinct items (before the final
CoC companion refinement). The feed content differed slightly in time from
the user's earlier V4 run, so these are observations, not a perfectly
controlled comparison. 50 software tests passed, including regressions
for quote schema/flat sample, snapshot timing, routine filings, companion
dedup and stricter quality gates. No claim of verified live V3 market
behavior or strategy profitability is made.

Only after confirming locally, optionally add --send or enable the existing
private-repository workflows. Keep credentials private. Verify the candle
integration and Telegram messages on your own environment.
