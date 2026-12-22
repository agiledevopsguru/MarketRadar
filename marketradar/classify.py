"""Conservative keyword-based triage; not a price prediction."""
import csv
import re
from dataclasses import dataclass
from pathlib import Path
import hashlib
from .feeds import Item
from .intelligence import order_value

def norm(s):
    s = s.lower().replace("&", " and ")
    s = re.sub(r"\b(limited|ltd|incorporated|corp)\b", "", s)
    return re.sub(r"^the ", "", re.sub(r"[^a-z0-9]+", " ", s).strip())

class CompanyMap:
    def __init__(self, path):
        self.by_alias = {}
        self.symbols = {}
        self.load(path)

    def load(self, path):
        if not Path(path).is_file():
            return
        with open(path, encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                company = row.get("company") or row.get("Company Name", "")
                symbol = row.get("symbol") or row.get("Symbol", "")
                sector = row.get("sector") or row.get("Industry", "")
                sector = {
                    "Automobile and Auto Components": "Auto & Auto Components",
                    "Financial Services": "Banking & Financial Services",
                    "Information Technology": "IT & Technology",
                    "Healthcare": "Pharma & Healthcare",
                    "Oil Gas & Consumable Fuels": "Oil & Gas",
                    "Metals & Mining": "Metals & Mining",
                    "Power": "Power & Renewables",
                    "Capital Goods": "Infrastructure & Engineering",
                    "Fast Moving Consumer Goods": "FMCG & Consumer",
                }.get(sector, sector)
                if not company or not sector:
                    continue
                record = (company, symbol, sector)
                for alias in [company, *row.get("aliases", "").split("|")]:
                    if norm(alias):
                        self.by_alias.setdefault(norm(alias), record)
                if symbol:
                    self.symbols.setdefault(symbol.upper(), record)

    def identify(self, item):
        if item.company:
            result = self.symbols.get(item.symbol.upper()) or self.by_alias.get(norm(item.company))
            return result or (item.company, item.symbol, "Sector unclassified")
        # News feeds don't necessarily name a ticker; only use an unambiguous
        # company name, not arbitrary short ticker substrings.
        text = " " + norm(item.title) + " "
        matches = {record for alias, record in self.by_alias.items()
                   if len(alias) >= 5 and " " + alias + " " in text}
        return next(iter(matches)) if len(matches) == 1 else (item.title, "", "Sector unclassified")

# Specific negative signals first; "order" alone does not mean a customer order.
RULES = [
    ("Order cancelled / lost", "Negative", 3, r"\b(?:order|contract|project)\b.{0,55}\b(?:cancelled|canceled|terminated|revoked)\b|\b(?:cancellation|termination)\s+of\s+(?:an?\s+)?(?:order|contract)\b"),
    ("Regulatory / legal development", "Review", 3, r"\b(?:tax demand|demand notice|show.cause notice|penalty|penalties|default on|fraud|insolvency|order passed by|order from the (?:tax|court|tribunal)|sebi order|regulatory action|warning letter|adverse observation|court order|tribunal order|tax order|income.tax order)\b"),
    ("Order / contract win", "Potentially positive", 3, r"\b(?:purchase orders?|work orders?|supply orders?|material supply order|export orders?|letter of award|letter of acceptance|bagging of orders?|bagged (?:an? |new )?orders?|bags? (?:an? |new |fresh |major )?(?:(?:rs\.?|inr|₹)\s*)?[\d,.]*(?:\s*(?:crore|cr|million|billion))?\s*orders?|(?:secur(?:e[sd]?|ing)|received|awarded|wins?|winning)\s+(?:an?\s+|new\s+|major\s+|fresh\s+)?(?:[\w₹.,-]+\s+){0,7}(?:orders?|contracts?)\b|award of (?:orders?|contracts?)|receipt of (?:an? )?contracts?)\b"),
    ("Regulatory approval", "Potentially positive", 3, r"\b(?:usfda approval|fda approval|marketing authori[sz]ation|regulatory approval|drug approval|received approval from (?:usfda|fda|dcgi))\b"),
    ("Acquisition / merger", "Review", 2, r"\b(?:acquisition of (?:an? |equity |[\d.]+% )?\b|merger|acquire[sd]? (?:a|an|stake|majority|[\d.]+\s*%)|takeover)\b"),
    ("Capacity / expansion", "Review", 2, r"\b(?:capacity expansion|new manufacturing (?:facility|plant)|commissioning of|commercial production|capital expenditure|greenfield project|new facility)\b"),
    ("Capital / corporate action", "Review", 2, r"\b(?:bonus (?:issue|shares)|stock split|buyback|buy.back|qualified institutional placement|rights issue|fund raising|fundraising)\b"),
    ("Business agreement / partnership", "Review", 2, r"\b(?:strategic partnership|joint venture|memorandum of understanding|signed (?:an? )?(?:agreement|mou)|letter of intent)\b"),
    ("Integrated financial filing", "Review", 1, r"integrated filing.?.? financials"),
    ("Financial results", "Review", 1, r"\b(?:financial results|quarterly results|earnings results|net profit|profit after tax)\b"),
    ("Dividend", "Review", 1, r"\b(?:declared|recommended|declaration of)\s+(?:an?\s+|interim\s+|final\s+)?dividend\b"),
    ("Order received — type unclear", "Review", 1, r"\b(?:order received|receipt of order|orders received)\b"),
]
COMPILED = [(a,b,c,re.compile(d,re.I)) for a,b,c,d in RULES]
NOISE = re.compile(r"\b(?:newspaper (?:advertisement|publication)|trading window|loss of share certificate|investor grievance|declaration of nav|net asset value|allotment of units|allotment of.*ESOP|analyst (?:meet|meeting)|concall transcript|record date|regulation 29\(2\)|regulation 31\(1\)|regulation 74\(5\)|notice of (?:board meeting|agm)|intimation of board meeting)\b",re.I)
FUND = re.compile(r"\b(?:mutual fund|exchange traded fund|etf|idcw|direct growth|direct - growth|regular - growth|fund of funds|FMP)\b",re.I)
AMOUNTS = re.compile(r"(?<![\w.])(?:(?:₹|rs\.?|inr)\s*)?\d[\d,]*(?:\.\d+)?\s*(?:crores?|cr\.?|lakhs?|lacs?|million|billion)\b",re.I)

@dataclass(frozen=True)
class Event:
    key: str
    item: Item
    company: str
    symbol: str
    sector: str
    category: str
    sentiment: str
    priority: int
    amount_mentions: tuple[str, ...]
    filing_mentions: tuple[str, ...] = ()
    order_value_text: str = ""
    order_value_crore: float | None = None
    value_source: str = ""
    alternate_links: tuple[tuple[str,str], ...] = ()

def amounts(text):
    unique = {}
    for match in AMOUNTS.finditer(text):
        value = re.sub(r"\s+", " ", match.group()).strip()
        key = value.casefold().replace(",", "")
        unique.setdefault(key, value)
    return tuple(unique.values())[:5]

def filing_text(item):
    # NSE subject codes are taxonomy, not evidence of a new event.
    text = item.description if item.company else item.title + " " + item.description
    return re.split(r"\|\s*SUBJECT\s*:",text,maxsplit=1,flags=re.I)[0].strip()

def classify(item, companies, minimum=2):
    text = filing_text(item)
    # Routine ownership notifications are not company acquisitions. Genuine
    # company-level mergers/acquisitions can still match explicit substantive language.
    if re.search(r"\b(?:exchange has received (?:the )?(?:updates on )?(?:revised )?disclosure|disclosure under regulation (?:29|10)\s*\(|substantial acquisition of shares (?:&|and) takeovers regulations)\b",text,re.I):
        return None
    # Negated regulatory language is not evidence of adverse observations.
    text = re.sub(r"\bno\s+adverse observation(?:s)?\b","",text,flags=re.I)
    if re.search(r"\b(?:allotment of securities|allotment of (?:equity )?shares|exercise of (?:options|esops?))\b",text,re.I) and not re.search(r"\b(?:bonus issue|stock split|rights issue|new qualified institutional placement|new fund raising|new fundraising|buyback)\b",text,re.I):
        return None
    if not text.strip() or FUND.search(item.title) or (item.code and item.code.startswith("9")) or "/content/debt/" in item.url.lower():
        return None
    if NOISE.search(text) and not any(p.search(text) for _,_,n,p in COMPILED if n == 3):
        return None
    for category, sentiment, priority, pattern in COMPILED:
        if pattern.search(text):
            # Bare 'order received' (often legal filings) is not a win.
            if re.fullmatch(r"(?:intimation of )?(?:order received|receipt of (?:an? )?order|orders received)(?: [.]?)?", norm(text)):
                category, sentiment, priority = "Order received — type unclear", "Review", 1
            if category == "Order / contract win" and re.search(
                 r"\b(?:no new orders?|not received (?:any |an? )?orders?|not yet received|bidding for|invit(?:ed|es|ing) bids|tender floated|order expected|orders? (?:are |is )?expected|plans? to bid)\b", text, re.I):
                category, sentiment, priority = "Order received — type unclear", "Review", 1
            if priority < minimum:
                return None
            company, symbol, sector = companies.identify(item)
            # Link-level identity, plus same-company/same-time exact description
            # deduplication for cross-listings handled in the store.
            identity = item.url if item.direct_link else "|".join((
                    item.source,item.title,item.published.isoformat(),item.description))
            key = hashlib.sha256(identity.encode()).hexdigest()
            value, crore = order_value(text) if category == "Order / contract win" else ("", None)
            return Event(key, item, company, symbol, sector, category, sentiment,
                         priority, amounts(text), order_value_text=value,
                         order_value_crore=crore, value_source="announcement" if value else "")
    return None
