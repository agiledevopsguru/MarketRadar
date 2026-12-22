"""Explainable news relevance; never a forecast of stock returns."""
import re
from pathlib import Path
from datetime import timedelta
from decimal import Decimal, InvalidOperation

# Require a currency or an Indian denomination directly following a strong
# value phrase. Do not choose the biggest arbitrary amount in a PDF.
MONEY = r"(?P<currency>₹|Rs\.?|INR)?\s*(?P<value>\d[\d,]*(?:\.\d+)?)\s*(?P<unit>crores?|cr\.?|lakhs?|lacs?|millions?|billions?)\b"
VALUE = re.compile(
    r"\b(?:total\s+(?:order|contract|orders|orders?\s+booked)\s+value|"
    r"(?:order|contract|purchase order|work order|supply order)\s+value|"
    r"(?:orders?|contracts?)\s+(?:worth|valued\s+at|amounting\s+to|aggregating\s+to|of\s+approximately)|"
    r"(?:purchase|work|supply)\s+orders?\s+for|aggregating\s+to|"
    r"aggregate\s+(?:order|contract)\s+value)\b"
    r"\s*(?:of|is|at|to|approximately|approx\.?|around|about|:|-)*\s*"
    + MONEY, re.I
)

def order_value(text):
    """Return explicitly labelled contract amount (text, INR crore), or no claim."""
    flat = re.sub(r"\s+", " ", text or "")
    candidates = []
    for match in VALUE.finditer(flat):
        unit = match["unit"].lower().rstrip(".")
        if not match["currency"] and unit.startswith(("million", "billion")):
            continue
        value = Decimal(match["value"].replace(",", ""))
        if unit.startswith(("lakh", "lac")):
            value /= 100
        elif unit.startswith("million"):
            value /= 10
        elif unit.startswith("billion"):
            value *= 100
        # Only a stated value; amounts of component/category orders aren't
        # assumed to be the total if several distinct values are found.
        rendered = re.sub(r"\s+", " ", match.group()[match.start("currency")-match.start() if match["currency"] else match.start("value")-match.start():]).strip()
        candidates.append((rendered, float(value)))
    if not candidates:
        return "", None
    # First explicit total beats component mentions; otherwise require one
    # unique candidate value (ambiguous if multiple different ones).
    totals = []
    for m in VALUE.finditer(flat):
        if m.group().lower().startswith(("total ", "aggregate ")):
            totals.append(m)
    if len({v for _,v in candidates}) == 1:
        return candidates[0]
    if totals:
        total = totals[0].group()
        if len(totals) == 1:
            return order_value(re.sub(r"^total\s+|^aggregate\s+", "", total, flags=re.I))
    return "", None

def read_watchlist(path):
    if not Path(path).is_file():
        return set()
    return {line.partition("#")[0].strip().upper() for line in Path(path).read_text(encoding="utf-8").splitlines()
            if line.partition("#")[0].strip()}

def attention(event, now, watchlist=()):
    """0–100 *review priority*, not probability or investment rating."""
    score = {1:20, 2:45, 3:65}.get(event.priority, 20)
    reasons = [f"{event.category}"]
    if event.item.direct_link:
        score += 8
        reasons.append("direct filing link")
    else:
        score -= 10
        reasons.append("no direct attachment")
    age = max(now-event.item.published, timedelta())
    if age <= timedelta(hours=3):
        score += 10
        reasons.append("published within 3h")
    elif age <= timedelta(hours=24):
        score += 5
        reasons.append("published within 24h")
    if event.order_value_crore is not None:
        value=event.order_value_crore
        score += 12 if value>=500 else 8 if value>=100 else 5 if value>=10 else 2
        reasons.append("explicit stated order amount (nominal, not revenue-adjusted)")
    if event.symbol and event.symbol.upper() in watchlist:
        score += 12
        reasons.append("your watchlist")
    return max(0,min(100,score)), reasons
