"""Telegram transport; tokens never printed, even on HTTP failures."""
import json
import os
import urllib.request
import urllib.error
import time
import re
from collections import defaultdict
from .feeds import IST
from .intelligence import attention
from .presentation import Message,Card,pages,chart_url

def credentials():
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        raise RuntimeError("Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID first.")
    if not re.fullmatch(r"\d+:[A-Za-z0-9_-]+", token):
        raise RuntimeError("Invalid bot token format.")
    return token, chat_id

def api(token, method, payload):
    if not re.fullmatch(r"\d+:[A-Za-z0-9_-]+", token):
        raise RuntimeError("Invalid bot token format.")
    data = json.dumps(payload, ensure_ascii=False).encode()
    request = urllib.request.Request("https://api.telegram.org/bot" + token + "/" + method,
        data=data, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            result = json.loads(response.read())
    except urllib.error.HTTPError as exc:
        # Do not print the exception or request URL (it embeds the token).
        raise RuntimeError(f"Telegram API failed (HTTP {exc.code}). Check token, chat ID and bot permissions.") from None
    except Exception:
        raise RuntimeError("Telegram connection failed or returned an invalid response. Delivery may be uncertain.") from None
    if not result.get("ok"):
        raise RuntimeError("Telegram API rejected the request.")
    return result.get("result")

def send(text):
    token, chat_id = credentials()
    payload={"chat_id":chat_id,"text":str(text),"link_preview_options":{"is_disabled":True}}
    if isinstance(text,Message):
        payload["text"]=text.html
        payload["parse_mode"]="HTML"
        if text.keyboard:payload["reply_markup"]={"inline_keyboard":[list(row) for row in text.keyboard]}
    api(token,"sendMessage",payload)
    time.sleep(1.05)

def chat_ids():
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("Set TELEGRAM_BOT_TOKEN first; start your bot in Telegram and send /start.")
    updates = api(token, "getUpdates", {"limit":100})
    ids = sorted({str(u["message"]["chat"]["id"]) for u in updates
                  if "message" in u and "chat" in u["message"]})
    return ids

def block(e, now=None, watchlist=()):
    from .presentation import safe_url
    name=e.company+(f' ({e.symbol})' if e.symbol else '')
    icon={"Negative":"🔴","Potentially positive":"🟢","Review":"🟡"}.get(e.sentiment,"🟡")
    c=Card(icon+' '+name,group=e.sector,key=e.key)
    c.bold(e.category)
    priority='HIGH' if e.priority==3 else 'MEDIUM' if e.priority==2 else 'REVIEW'
    text=priority+' • '+e.sentiment
    if now:text+=f' • Review {attention(e,now,watchlist)[0]}/100'
    c.italic(text)
    if e.order_value_text:
        c.field('💰 Stated order amount',e.order_value_text)
        c.italic(f'Value source: {e.value_source}; verify context')
    elif e.category=="Order / contract win" and (e.amount_mentions or e.filing_mentions):
        c.field('💰 Other amounts (not order value)',', '.join(e.amount_mentions or e.filing_mentions))
    excerpt=re.split(r"\|\s*SUBJECT\s*:",e.item.description or e.item.title,maxsplit=1,flags=re.I)[0].strip()
    if len(excerpt)>185:excerpt=excerpt[:182].rstrip()+'…'
    c.text(excerpt)
    c.italic(f'🕒 {e.item.source} • {e.item.published.astimezone(IST):%d %b, %I:%M %p IST}')
    label=e.symbol or (e.company if len(e.company)<=18 else e.company[:16].rstrip()+'…')
    if not e.item.direct_link:c.text('⚠️ no direct attachment — announcements index only')
    if not safe_url(e.item.url):c.text('⚠️ Source link unavailable or unsupported.')
    c.action(f'📄 {label} '+('filing' if e.item.direct_link else 'index'),e.item.url)
    if e.alternate_links:
        source,url=e.alternate_links[0]
        c.link(f'Also filed via {source}',url)
        if not e.symbol:c.action(f'📄 {label} {source}',url)
    if e.symbol:c.action(f'📈 {e.symbol} chart',chart_url(e.symbol))
    return c.build()

def messages(events,status,now,mode,total,limit=3400,watchlist=()):
    """Categorized compact native HTML cards; underlying event IDs unchanged."""
    label={"digest":"📰 CORPORATE NEWS DIGEST","live":"⚡ HIGH-PRIORITY NEWS","post":"🌙 POST-MARKET DIGEST","demo":"🧪 DEMO — SYNTHETIC DATA"}[mode]
    header=f'📡 MarketRadar | {label}\n{now.astimezone(IST):%d %b %Y, %I:%M %p IST}\nShowing {len(events)} of {total} unsent matching events.'
    # Full feed status retained, with no claim of complete coverage.
    header+='\nSources: '+' • '.join(x.split(' (',1)[0] for x in status)
    grouped=defaultdict(list)
    for e in events:grouped[e.sector].append(e)
    blocks=[block(e,now,watchlist) for entries in grouped.values() for e in entries]
    if not blocks:blocks=['No new matching announcements in the available data. This does not prove no news occurred.']
    footer='Review priority is relevance, not a price forecast. Verify original filings; coverage may be incomplete.'
    yield from pages(header,blocks,footer,limit=min(limit,3200),max_cards=5)
