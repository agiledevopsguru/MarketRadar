# MarketRadar v2 — Upgrade guide

The 1.x release continues to work. This release adds explainable review
prioritization and better source observability while retaining the original
Telegram credentials, scheduling cadence and SQLite event storage.

## Quick start (no API keys required)

Extract this version to a NEW directory, keeping your working v1 intact.

```bash
cd MarketRadar
python3 -m unittest discover -s tests -v
python3 -m marketradar.cli demo
python3 -m marketradar.cli audit --no-pdf
python3 -m marketradar.cli digest --limit 10
python3 -m marketradar.cli stats
```

The demo is synthetic. The audit is live and writes relevant events to SQLite,
but never sends Telegram notifications. The digest is a preview unless you
supply `--send`. With a connected bot, the existing instructions in README.md
still apply.

## Improvements

- NSE and BSE are fetched concurrently, with one bounded transient-failure
  retry. No API keys, scraping protected sites, or block bypass techniques.
- Source audit accounts for raw entries, missing attachment links, rejected
  items, lookback exclusions, filtered notices and matched notices, plus
  already-seen and merged duplicate candidates.
- Linkless notices are screened rather than dismissed. When matched, the
  original source title and timestamp are kept and the official exchange
  announcements index is explicitly labeled as index-only. A direct filing
  link is not fabricated.
- Exact URL dedup plus normalized cross-exchange description checks. Additional
  direct filing links are preserved, with alias keys remembered in SQLite.
  Fuzzy merges require high text similarity, the same company/category, a
  ten-minute window and identical numeric tokens.
- Strong value-phrase parsing distinguishes stated order value from miscellaneous
  amounts in an announcement or PDF. Ambiguous or conflicting values are not
  treated as a confirmed total. Read the actual filing for context; multi-year
  contracts, tax, cancellation conditions and margins matter.
- Review priority score (0–100): category relevance, a direct link, recency,
  an explicit order-value phrase, and optional watchlist membership. This is
  **not** expected stock-price gain, an investment rating, probability, or a
  calibrated materiality metric.
- Optional Nifty 500 and Nifty Microcap 250 constituent roster refresh using
  public exchange CSV links. Verified manual company aliases override these.
  Some smaller or BSE-only companies still require manual sector mapping.
- `stats` shows retained events, pending/delivered counts, sectors, unclassified
  company names and the five most recent collection runs.
- GitHub Actions manual run options now include audit and stats. The default
  schedule and secrets are unchanged.

## Set your watchlist

Open `config/watchlist.txt`. Uncomment examples or add one exact NSE ticker
per line (e.g. GAIL, TALBROAUTO, BELRISE). Nothing is preselected. Other stocks
are still screened: watchlist membership boosts review priority, it does not
hide other stocks. To use another list, pass `--watchlist /path/to/list.txt`.

## Upgrade in place (optional)

If you already rely on v1's delivery history, first stop any running instance
and back up the v1 directory, especially `.state/` and `config/`. Then unpack
v2 into a separate directory and copy your previous `.state/` directory to
the new project root. Review any custom changes to `config/companies.csv` and
merge them manually; don't overwrite the new source config with the old one.
V2 reads the original schema and adds two new tables, without discarding
existing delivery data. The source URL keys for existing direct links are
unchanged. Older records may not include new amount or alternate-link fields.

If using GitHub, commit the updated files to your existing private repository
after reviewing the change. Keep the same workflow cache prefix so existing
state may be restored. Confirm your existing secrets are still present and
run the test-telegram and digest workflow previews. Github cache persistence
is best effort; a lost cache can cause repeat alerts.

## How to interpret the audit

- **raw**: feed records including funds, debt and routine disclosures.
- **screened**: usable items (direct link or known source index with date/title).
- **no direct link**: entries without direct HTTPS attachments; some may be
  screened and ultimately filtered.
- **rejected**: no usable date/title or no allowed source link/index.
- **out of window**: outside the configured lookback.
- **filtered**: did not match configured priority/keyword rules.
- **matched**: a candidate for review. `index-only` within matched reveals how
  many lack a direct attachment.
- **new / already seen / merged duplicates**: how matching candidates affect
  the stored event list.

If all sources are unavailable, the run returns a nonzero status. If one
source fails, the other still works and the report states partial coverage.
Freshness is reported as time since newest feed entry; it is not a guarantee
that the exchange feed contains every announcement.

## Next roadmap

1. Observe 1–2 weeks of digest/alert runs, recording false positives, misses,
   delays, unknown-company mappings and duplicate errors.
2. Add permitted government and regulator release feeds after validating source
   availability and editorial filtering. Do not scrape restricted news services.
3. Add verified financial figures and compare a contract amount to disclosed
   annual revenue; distinguish recurring orders, project duration and execution
   risk. Do not mistake a small absolute order for immateriality, or a large
   absolute order for a guaranteed market move.
4. Add a dashboard, metrics, and paper evaluation using timestamped events (no
   trading execution). Evaluate precision, recall against a labeled sample,
   delivery latency, source uptime and duplicates per 100 candidates.
5. Move to faster, durable hosting only once needed and authorized; optional
   local/paid AI or other services are not required for these foundational steps.

## Source notes

- Both primary corporate announcement feeds and the Nifty 500 roster are the
  same public sources as v1.
- The optional Microcap 250 source is linked in NSE's index description:
  https://www.nseindia.in/static/products-services/indices-nifty-microcap-250-index
- PDF extraction remains optional and limited to a few official PDFs per run.
  The bot never turns miscellaneous PDF numbers into a buy signal.
