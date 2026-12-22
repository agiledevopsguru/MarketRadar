# MarketRadar v4.2 — News, fundamentals & technical intelligence

A rules-based, sector-wise corporate-announcement radar written in Python 3.12.
No AWS, Docker, Gemini, OpenAI API, paid AI model, or always-on server required.
The initial goal is a weekday morning digest of significant company filings,
with inexpensive scheduled collection and optional intraday notifications.

## V4.2 — Telegram presentation

See [UPGRADE-v4.2.md](UPGRADE-v4.2.md) for the native Telegram layout with
HTML headings, emoji sector labels, compact risk tables, inline filing/chart
links and automatic pagination. No changes to the V4.1 analysis, ranking,
selection, provider calls, thresholds, workflows or database schema.

Preview every layout with fictional data:

    python3 -m marketradar.ui_preview

To send the fictional preview to your configured Telegram chat:

    python3 -m marketradar.ui_preview --send

## V4.1 corrective release

See [UPGRADE-v4.1.md](UPGRADE-v4.1.md) for the V3 quote endpoint,
explicit previous-close validation, fresh-snapshot timing fix, compact
material-news digest, and liquid-universe research filters.
This is a quality/diagnostics release, not a new trading strategy.

## Phases 4, 5, 6 and 8: technical research

See [UPGRADE-v4.md](UPGRADE-v4.md) for the new technical engine, completed-candle
breakout and volume confirmation, hypothetical risk-level calculator, optional
daily swing-chart analysis, and sampled market/sector context. No backtesting
or trading journal is included. Existing v1–v3 commands remain supported.

## Phase 3: daily intelligence

Start with [UPGRADE-v3.md](UPGRADE-v3.md) for the new daily watchlists, read-only
Upstox integration, local commands, and private scheduling. All existing V2
news commands remain available. A free official NSE completed-session scan
works without a broker token. Financial and current-session quote data require
an authorized Upstox Analytics Token or verified manual fundamental data.

## What it does

- Reads **public NSE and BSE corporate-announcement RSS feeds**, not protected site APIs.
- Finds likely order/contract wins, cancellations, regulatory issues/approvals,
  acquisitions, expansions, capital actions and partnerships.
- Keeps low-priority ambiguous "order received" items out of the default digest.
  A court, tax, or regulatory order is NOT automatically a commercial order win.
- Extracts amount mentions (e.g. Rs 1,000 crore) without adding them up or
  assuming that every amount is the total order value.
- Optionally reads the first three pages of a limited number of official order
  PDFs with the local `pdftotext` utility (if already installed).
- Groups by sector, tracks unseen alerts in SQLite, and links to the original filing.
- Shows whether each feed succeeded or failed, and warns that coverage is partial.
- Splits long messages to respect Telegram's message length limit.
- Sends personal notifications to your own Telegram bot using environment secrets.

It is not AI-powered in v2. "High priority" means a keyword match worth reading,
NOT a prediction of how much a share price will rise or a recommendation to buy.

## 1 — Try it locally (no credentials needed)

Extract the ZIP and enter the MarketRadar folder. Python 3.12+ is recommended;
Python 3.10+ should also work. The project uses only the Python standard library.
On Windows without an IANA time-zone database, install `tzdata` or use WSL.

```bash
cd MarketRadar
python3 -m unittest discover -s tests -v
python3 -m marketradar.cli demo
```

The demo contains **synthetic examples**, including the Talbros scenario, not live news.
To preview actual current corporate announcements without sending anything:

```bash
python3 -m marketradar.cli digest --limit 15
```

The program prints the source status, relevant event count, and formatted message.
If your network blocks the exchange feeds, try again later; it will not invent news.

For optional PDF amount extraction on Debian/Ubuntu:

```bash
sudo apt-get update && sudo apt-get install poppler-utils
```

No PDF extraction occurs if the executable is missing or the document cannot be read.

## 2 — Create your Telegram bot (about 3 minutes)

1. Open Telegram and search for the official [@BotFather](https://t.me/BotFather).
2. Send `/newbot` and follow the instructions. Choose a name such as MarketRadar.
   The unique username must end in `bot`.
3. Copy your new bot's token. Treat it like a password. Do not share it in chat, commit
   it to GitHub, paste it in a screenshot, or put it in a browser URL.
4. Open your new bot in Telegram and send `/start`.
5. In your local Bash terminal, set the token without echoing it:

```bash
read -rsp "Bot token: " TELEGRAM_BOT_TOKEN; echo
export TELEGRAM_BOT_TOKEN
python3 -m marketradar.cli chat-id
```

The program lists chat IDs from incoming messages without printing the token.
Choose your private chat ID (for a new bot just started by you, there should be
one). If there is no result, send `/start` again. If the bot has an existing
webhook, Telegram's getUpdates may not be available; preferably use a fresh bot.

```bash
read -rp "Your chat ID: " TELEGRAM_CHAT_ID
export TELEGRAM_CHAT_ID
python3 -m marketradar.cli test-telegram
```

You should receive a short connection-test message. To send the synthetic example:

```bash
python3 -m marketradar.cli demo --send
```

To send actual filtered news, retaining seen/sent history:

```bash
python3 -m marketradar.cli digest --send --limit 30
```

When finished with this terminal, remove the variables:

```bash
unset TELEGRAM_BOT_TOKEN TELEGRAM_CHAT_ID
```

## 3 — Run automatically while your laptop is off

**GitHub Actions is included.** Recommended: a private repository so message
previews and cached source records are not public. GitHub usage and runner
minute allowances depend on your plan; the included schedule is not guaranteed
to be free. The workflow runs with read-only repository permissions.

1. Create an empty private repo on GitHub (e.g. `market-radar`).
2. From the extracted MarketRadar directory, upload the entire project, **including
   the hidden `.github/workflows/market-radar.yml`**. Example if using Git:
   ```bash
   git init -b main
   git add .
   git commit -m "Initial MarketRadar implementation"
   git remote add origin https://github.com/YOUR_USERNAME/market-radar.git
   git push -u origin main
   ```
3. Go to your repo -> **Settings -> Secrets and variables -> Actions -> Secrets**.
4. Choose **New repository secret** and create exactly:
   - `TELEGRAM_BOT_TOKEN`
   - `TELEGRAM_CHAT_ID`
5. Go to **Actions -> MarketRadar -> Run workflow**. Select `test-telegram` and
   tick **deliver** to send the connection-test message.
6. Next select `digest`, leave **deliver** unchecked, and inspect the job logs.
   If the preview looks good, run `digest` with **deliver** enabled.
7. Keep the workflow on the default branch. The normal schedule is active once
   GitHub accepts the workflow. Run history and failures are visible in Actions.

### Default schedule (IST)

| Time | Purpose | Telegram? |
| --- | --- | --- |
| Mon–Fri 8:30 AM | Morning digest (new unsent matching news) | Yes |
| Mon–Fri 9:00 AM–8:00 PM, every 30 minutes | Collect RSS entries | No |
| Sat–Sun 11:30 AM and 5:30 PM | Weekend collection | No |

The weekday schedule is not holiday-aware. All times are approximate: GitHub
can delay or skip scheduled jobs. This is **not** a real-time trading feed.
The cron expressions in the workflow are written in UTC (IST is UTC+5:30).

For **optional** intraday high-priority alerts, in the same Actions settings
open the **Variables** tab and add repository variable
`ENABLE_LIVE_ALERTS` = `true`. During market hours, the scheduled collection
runs can send high-priority unseen items roughly every 30 minutes. Lower
priority alerts remain for the morning digest. No regular intraday Telegram
notifications are sent by default.

To get a post-market report on demand, use workflow dispatch mode `post`
with deliver=true.

## 4 — Configuration

| File / parameter | Purpose |
| --- | --- |
| `config/sources.json` | Allowed RSS sources and enable/disable toggle |
| `config/companies.csv` | Seed company names, NSE symbols, sector aliases |
| `config/ind_nifty500list.csv` (optional) | Manually supplied official constituent CSV |
| `.state/ind_nifty500list.csv` | Cached official sector roster, refreshed best-effort weekly |
| `.state/news.sqlite` | Event and delivery state |
| `--hours 96` | Initial/max lookback, including weekends |
| `--limit 12` | Default maximum number shown per digest (override with --limit) |
| `--min-priority 2` | 3 = high only; 2 = high/medium; 1 = include low/review |
| `--pdf-budget 8` | Max new order PDFs examined per collection run |
| `--no-pdf` | Skip PDF retrieval |
| `--no-sector-refresh` | Use existing local sector mapping only |

The seed mapping covers selected companies, including Talbros, your other
watchlist companies, and several major sectors. The official Nifty 500 and Nifty Microcap 250 rosters
broaden the classification when accessible. Other companies are not
excluded: they appear under **Sector unclassified**, which can be corrected
by adding aliases and sectors in the CSV. The sector labels are descriptive,
not an official sector index taxonomy.

Useful commands:

```bash
python3 -m marketradar.cli collect --no-pdf
python3 -m marketradar.cli digest --hours 16 --limit 20
python3 -m marketradar.cli live --send
python3 -m marketradar.cli post --send
```

`collect` only stores data. `digest`, `post` and `live` preview by default;
add `--send` explicitly. Successful Telegram sends mark corresponding event
keys as delivered. A preview never marks them.

### Sources and scope

- NSE's public [RSS directory](https://www.nseindia.in/static/rss-feed).
  Feed: https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml
- BSE corporate-announcement RSS:
  https://www.bseindia.com/data/xml/announcements.xml
- NSE's public [Nifty 500 constituent list](https://www.nseindia.in/static/products-services/indices-nifty500-index).
- [Telegram Bot API](https://core.telegram.org/bots/api).
- [GitHub scheduled workflows](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule).
- [Economic Times RSS terms](https://economictimes.indiatimes.com/rss.cms).
- [Moneycontrol terms](https://www.moneycontrol.com/cdata/termsofuse.php).

This initial release focuses on primary corporate filings. It deliberately does
not automate scraping Moneycontrol or Economic Times: these publishers impose
restrictions on automated extraction/aggregation or redistribution. Add other
suitable HTTPS RSS/Atom feeds to sources.json only when their terms allow your
intended personal automated use. News feeds need kind "news"; matching is
headline-based and conservative, and unknown sectors remain unclassified.
Do not use this as a publicly distributed or commercial feed without reviewing
source terms and obtaining any necessary licenses.

## 5 — Known limitations

- Official exchange RSS feeds may be unavailable temporarily, truncated, delayed,
  omit attachments or contain updates too generic to classify. No guarantee every
  NSE/BSE event is captured. Entries lacking a usable timestamp or title are rejected. Entries lacking an HTTPS
  attachment can be screened through the explicitly configured official exchange
  index; qualifying items are labeled index-only, not claimed to have a direct filing.
  Many linkless items are routine fund NAVs.
- No price feed, technical analysis, buy/sell signals, or predicted returns.
  Priority is only a rule-based relevance indication. Rules can produce false
  positives and false negatives, and a large contract amount alone says little
  about profitability or market reaction.
- PDF extraction is best-effort, limited to a few pages and a small fetch budget.
  Scanned PDFs, tables and inaccessible attachments may not yield amounts.
- GitHub Actions uses an **evictable cache** to persist SQLite on runners. State
  may be lost, especially after inactivity, causing repeated alerts. Keep a
  private repo; caches are not a durable production database. Network timeouts
  after a Telegram send can cause repeats because receipt was not confirmed.
- Cross-exchange duplicate filtering matches normalized descriptions within ten
  minutes, with cautious detailed-text similarity and matching numeric tokens.
  Distinct but similar filings can still be merged or duplicate notices missed.
  The bot preserves an alternate direct link when available.
- Initial digest can include up to 96 hours of unsent events; after a daily
  digest, already-sent matched events are excluded. Excess events beyond the cap
  remain pending until they age out. Weekend and holiday coverage is best effort.
- A 30-minute schedule and RSS polling cannot guarantee news reaches you before
  the market reacts. Review Actions minutes / billing. Disable the optional
  intraday schedule/collector if necessary.
- Actual Telegram delivery requires your token and chat ID. Never ask anyone to
  send you a bot token publicly. Revoke it in BotFather if it is exposed.

## Project structure

```
MarketRadar/
├── .github/workflows/market-radar.yml
├── config/
│   ├── companies.csv
│   └── sources.json
├── marketradar/
│   ├── cli.py
│   ├── feeds.py
│   ├── classify.py
│   ├── sectors.py
│   ├── filings.py
│   ├── store.py
│   └── telegram.py
├── tests/test_radar.py
├── .gitignore
└── README.md
```
