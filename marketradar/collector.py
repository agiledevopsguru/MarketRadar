"""Concurrent source fetching with a transparent per-feed audit."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
import time
from .feeds import parse_detailed, read_url

def fetch(source):
    started = time.monotonic()
    try:
        for attempt in range(2):
            try:
                raw = read_url(source["url"])
                break
            except HTTPError as exc:
                if attempt or exc.code not in (500,502,503,504):
                    raise
                time.sleep(0.6)
            except (URLError, TimeoutError):
                if attempt:
                    raise
                time.sleep(0.6)
        items, stats = parse_detailed(raw, source)
        return items, {"source":source["name"],"ok":True,**asdict(stats),
                       "seconds":round(time.monotonic()-started,2),
                       "newest":max((i.published for i in items),default=None)}
    except Exception as exc:
        return [], {"source":source["name"],"ok":False,"error":type(exc).__name__,
                    "seconds":round(time.monotonic()-started,2)}

def collect(sources):
    with ThreadPoolExecutor(max_workers=min(3,len(sources))) as pool:
        return list(pool.map(fetch,sources))

def status(report, now):
    if not report["ok"]:
        return f'{report["source"]} UNAVAILABLE ({report["error"]})'
    newest = report["newest"]
    age = ""
    if newest:
        minutes = int(max(0,(now-newest).total_seconds())/60)
        age = f", newest {minutes}m ago" if minutes < 120 else f", newest {minutes//60}h ago"
        if minutes >= 24*60:
            age += " (may be stale/market closed)"
    return f'{report["source"]} OK ({report["direct"]} direct, {report["fallback"]} index-only, {report["rejected"]} rejected{age})'
