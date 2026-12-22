import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import sys
from .feeds import Item, IST
from .collector import collect, status
from .intelligence import read_watchlist, attention
from .classify import CompanyMap, classify
from .store import Store
from .filings import enrich
from .sectors import refresh_all
from .telegram import send, messages, chat_ids

ROOT = Path(__file__).resolve().parents[1]

def main(argv=None):
    p = argparse.ArgumentParser(description="Personal Indian corporate-news radar")
    p.add_argument("mode", choices=["collect","digest","live","post","demo","chat-id","test-telegram","stats","audit"])
    p.add_argument("--send", action="store_true", help="Deliver digest to Telegram; otherwise console preview")
    p.add_argument("--state", default=str(ROOT / ".state" / "news.sqlite"))
    p.add_argument("--sources", default=str(ROOT / "config" / "sources.json"))
    p.add_argument("--watchlist", default=str(ROOT / "config" / "watchlist.txt"))
    p.add_argument("--companies", default=str(ROOT / "config" / "companies.csv"))
    p.add_argument("--hours", type=int, default=96, help="Initial/maximum digest lookback; already delivered events excluded")
    p.add_argument("--limit", type=int, default=12)
    p.add_argument("--min-priority", type=int, choices=(1,2,3), default=2)
    p.add_argument("--pdf-budget", type=int, default=8, help="Max new order PDFs to inspect during one run")
    p.add_argument("--no-pdf", action="store_true")
    p.add_argument("--no-sector-refresh", action="store_true", help="Use local sector mappings only")
    args = p.parse_args(argv)
    if not 1 <= args.hours <= 168 or not 1 <= args.limit <= 100 or not 0 <= args.pdf_budget <= 30:
        p.error("hours 1–168, limit 1–100, PDF budget 0–30")
    try:
        return run(args)
    except (RuntimeError, ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 1

def run(args):
    now = datetime.now(timezone.utc)
    if args.mode == "chat-id":
        ids = chat_ids()
        print("\n".join(ids) if ids else "No messages yet. Open your bot and send /start, then retry.")
        return 0 if ids else 1
    if args.mode == "test-telegram":
        send("✅ MarketRadar connection test successful. No market data was sent.")
        print("Telegram connection confirmed.")
        return 0
    if args.mode == "stats":
        store = Store(args.state)
        try:
            stats = store.summary()
            print(f"Retained: {stats['retained']} | Sent: {stats['sent']} | Pending: {stats['pending']}")
            for sector,n in sorted(stats["sectors"].items(),key=lambda kv:kv[1],reverse=True):
                print(f"  {sector}: {n}")
            if stats["unclassified"]:
                print("Unclassified companies (add verified mappings to config/companies.csv):")
                for company in stats["unclassified"]:
                    print(" ",company)
            print("Recent runs (newest first):")
            for run in stats["recent_runs"]:
                print(run["at"]," | ",json.dumps(run["totals"]))
                for report in run["sources"]:
                    print(" ",report["source"], "OK" if report["ok"] else report["error"])
            return 0
        finally:
            store.close()
    watchlist=read_watchlist(args.watchlist)
    companies = CompanyMap(args.companies)
    # Optional user-supplied official constituent CSV; seed file overrides it.
    companies.load(ROOT / "config" / "ind_nifty500list.csv")
    if args.mode == "demo":
        examples = [
            ("Talbros Automotive Components Ltd", "Secures new orders worth ₹1,000 crore, including export orders of ₹700 crore and EV segment orders of ₹100 crore."),
            ("Hindustan Aeronautics Ltd", "Received a purchase order for ₹250 crore."),
            ("NTPC Ltd", "Commissioning of new renewable power capacity."),
            ("Bajaj Consumer Care Ltd", "Tax demand notice received."),
        ]
        events = [classify(Item("DEMO", title, desc, f"https://example.com/illustration/{i}",
                                now, title), companies) for i,(title,desc) in enumerate(examples)]
        events = [e for e in events if e]
        for msg, _ in messages(events, ["Synthetic example; not live news"], now, "demo", len(events), watchlist=watchlist):
            print(msg)
            if args.send:
                send(msg)
        return 0
    companies.load(ROOT / "config" / "ind_niftymicrocap250_list.csv")
    if not args.no_sector_refresh:
        for file in refresh_all(Path(args.state).parent):
            companies.load(file)
    else:
        for file in ("ind_nifty500list.csv","ind_niftymicrocap250_list.csv"):
            companies.load(Path(args.state).parent / file)
    print(f"Company mapping: {len(companies.symbols)} unique ticker symbols; unmapped notices retained.")
    sources = [s for s in json.loads(Path(args.sources).read_text(encoding="utf-8")) if s.get("enabled", True)]
    if not sources:
        raise ValueError("No enabled sources.")
    store = Store(args.state)
    try:
        remapped=store.remap(companies)
        if remapped:
            print(f"Updated sector mappings for {remapped} retained events.")
        source_status, candidates, successful = [], [], 0
        reports=[]
        cutoff=now-timedelta(hours=args.hours)
        for items, report in collect(sources):
            reports.append(report)
            source_status.append(status(report,now))
            if not report["ok"]:
                continue
            successful+=1
            report["outside_window"]=0
            report["filtered"]=0
            report["matched"]=0
            report["fallback_matched"]=0
            for item in items:
                if not cutoff<=item.published<=now:
                    report["outside_window"]+=1
                    continue
                event=classify(item,companies,args.min_priority)
                if event is not None:
                    candidates.append(event)
                    report["matched"]+=1
                    if not item.direct_link:
                        report["fallback_matched"]+=1
                else:
                    report["filtered"]+=1
        print("; ".join(source_status))
        print("FETCH AUDIT (entries are not necessarily distinct companies/news):")
        for report in reports:
            if not report["ok"]:
                print(f"  {report['source']}: failed ({report['error']})")
                continue
            print(f"  {report['source']}: raw {report['total']} | screened {report['direct']+report['fallback']} | "
                  f"no direct link {report['no_link']+report['invalid_link']} | rejected {report['rejected']} | "
                  f"out of window {report['outside_window']} | filtered {report['filtered']} | matched {report['matched']} (index-only {report['fallback_matched']}) | {report['seconds']}s")
        candidates.sort(key=lambda e:(attention(e,now,watchlist)[0],e.item.published),reverse=True)
        budget=0 if args.no_pdf else args.pdf_budget
        added=known=merged=0
        for event in candidates:
            if store.known(event.key):
                known+=1
                continue
            if store.duplicate(event):
                store.add(event)
                merged+=1
                continue
            if budget and event.category=="Order / contract win" and not event.order_value_text and event.item.direct_link:
                event=enrich(event)
                budget-=1
            if store.add(event):
                added+=1
            else:
                merged+=1
        store.prune(now-timedelta(days=14))
        totals={"matched":len(candidates),"new":added,"already_seen":known,"merged":merged}
        store.record_run(now,reports,totals)
        print(f"Matched {len(candidates)} | new {added} | already seen {known} | merged duplicates {merged}")
        if args.mode not in ("collect","audit"):
            minimum=3 if args.mode=="live" else args.min_priority
            pending=store.pending(cutoff,now,minimum,companies)
            pending.sort(key=lambda e:(attention(e,now,watchlist)[0],e.item.published),reverse=True)
            for msg,keys in messages(pending[:args.limit],source_status,now,args.mode,len(pending),watchlist=watchlist):
                print(msg)
                if args.send and (args.mode!="live" or keys):
                    send(msg)
                    store.mark_sent(keys)
        if not successful:
            print("All sources unavailable. No claim of full coverage.", file=sys.stderr)
            return 2
        return 0
    finally:
        store.close()

if __name__ == "__main__":
    sys.exit(main())
