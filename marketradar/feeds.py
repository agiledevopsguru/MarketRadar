"""RSS reader. Never scrapes HTML pages or bypasses source blocks."""
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
import re
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
UTC = timezone.utc
AGENT = "MarketRadar/2.0 (personal RSS reader)"
MAX_FEED = 12 * 1024 * 1024

class Cleaner(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
    def handle_data(self, data):
        self.parts.append(data)

def clean(value):
    p = Cleaner()
    p.feed(value or "")
    return re.sub(r"\s+", " ", " ".join(p.parts)).strip()

@dataclass(frozen=True)
class Item:
    source: str
    title: str
    description: str
    url: str
    published: datetime
    company: str = ""
    code: str = ""
    symbol: str = ""
    direct_link: bool = True

def read_url(url, max_bytes=MAX_FEED, timeout=15):
    if urllib.parse.urlsplit(url).scheme != "https":
        raise ValueError("Only HTTPS sources are supported")
    req = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        if urllib.parse.urlsplit(response.geturl()).scheme != "https":
            raise ValueError("Insecure redirect")
        data = response.read(max_bytes + 1)
        if len(data) > max_bytes:
            raise ValueError("Response exceeds configured size limit")
        return data

def publication_date(value, use_ist=True):
    if not value:
        return None
    value = value.strip()
    try:
        result = parsedate_to_datetime(value)
    except (TypeError, ValueError, OverflowError):
        result = None
    if result is None:
        try:
            result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            for fmt in ("%d-%b-%Y %H:%M:%S", "%d-%m-%Y %H:%M:%S",
                        "%d/%m/%Y %H:%M:%S", "%d-%b-%Y %H:%M",
                        "%a, %d %b %Y %H:%M:%S IST"):
                try:
                    result = datetime.strptime(value, fmt)
                    break
                except ValueError:
                    pass
    if result is None:
        return None
    if result.tzinfo is None:
        if not use_ist:
            return None
        result = result.replace(tzinfo=IST)
    return result.astimezone(UTC)

def local_name(tag):
    return tag.rsplit("}", 1)[-1].lower()

@dataclass
class ParseStats:
    total: int = 0
    direct: int = 0
    fallback: int = 0
    no_link: int = 0
    invalid_date: int = 0
    missing_title: int = 0
    invalid_link: int = 0
    rejected: int = 0

def valid_https(url):
    try:
        parts = urllib.parse.urlsplit(url)
        return parts.scheme == "https" and bool(parts.hostname) and len(url) <= 1200
    except ValueError:
        return False

def parse_detailed(raw, source):
    if re.search(br"<!DOCTYPE|<!ENTITY", raw, re.I):
        raise ValueError("Feed contains unsupported XML declarations")
    root = ET.fromstring(raw)
    if local_name(root.tag) not in ("rss", "feed", "rdf"):
        raise ValueError("Not an RSS or Atom document")
    items, stats = [], ParseStats()
    for node in root.iter():
        if local_name(node.tag) not in ("item", "entry"):
            continue
        stats.total += 1
        fields = {}
        for child in node:
            name = local_name(child.tag)
            if name == "link" and child.attrib.get("rel", "alternate") == "alternate":
                fields[name] = child.attrib.get("href") or clean(" ".join(child.itertext()))
            elif name != "link":
                fields.setdefault(name, clean(" ".join(child.itertext())))
        date = publication_date(fields.get("pubdate") or fields.get("published") or
                                fields.get("date") or fields.get("updated"),
                                source.get("kind") == "exchange")
        title = fields.get("title", "")
        desc = fields.get("description") or fields.get("summary") or fields.get("content", "")
        url = fields.get("link", "")
        if date is None:
            stats.invalid_date += 1
            stats.rejected += 1
            continue
        if not title:
            stats.missing_title += 1
            stats.rejected += 1
            continue
        direct = valid_https(url)
        if not direct:
            if not url:
                stats.no_link += 1
            else:
                stats.invalid_link += 1
            # A verified, configured announcements index may be used for
            # material notices lacking a PDF. Clearly label it, don't invent links.
            fallback = source.get("announcement_page", "")
            if source.get("kind") != "exchange" or not valid_https(fallback):
                stats.rejected += 1
                continue
            url = fallback
            stats.fallback += 1
        else:
            stats.direct += 1
        code = fields.get("scripcode", "")
        company = re.sub(r"\s*\(\d{6}\)\s*$", "", title) if source.get("kind") == "exchange" else ""
        items.append(Item(source["name"], title, desc, url, date, company,
                          code, fields.get("symbol", ""), direct))
    return items, stats

def parse(raw, source):
    items, stats = parse_detailed(raw, source)
    return items, stats.rejected
