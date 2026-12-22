"""Persistent alert state, cautious cross-listing dedup, and run diagnostics."""
import sqlite3
import json
import re
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from difflib import SequenceMatcher
from .feeds import Item
from .classify import Event, norm, classify

def core(event):
    text = (event.item.description or event.item.title).split("|SUBJECT:",1)[0]
    text = norm(text)
    name = norm(event.company)
    if name and text.startswith(name+" "):
        text = text[len(name):].strip()
    text = re.sub(r"^(?:has )?(?:informed (?:the )?(?:stock )?exchange (?:about|regarding)|intimation of|disclosure regarding)\s+", "", text)
    return text

def numbers(text):
    # Normalize formatting, not financial value. Conflicting numeric details
    # prevent fuzzy merges.
    return tuple(sorted(re.findall(r"\d+(?:\.\d+)?", text.replace(",",""))))

def same_notice(a,b):
    x,y=core(a),core(b)
    if len(x)>=18 and x==y:
        return True
    # An NSE XBRL filing with a PDF companion within two minutes for the
    # same CoC meeting. Preserve both links; avoid merging two numbered meetings.
    if a.item.source==b.item.source=='NSE' and a.category==b.category=='Regulatory / legal development' and norm(a.company)==norm(b.company):
        formats={a.item.url.lower().split('?')[0].rsplit('.',1)[-1],b.item.url.lower().split('?')[0].rsplit('.',1)[-1]}
        if formats=={'xml','pdf'} and abs((a.item.published-b.item.published).total_seconds())<=120 and 'committee of creditors' in x and 'committee of creditors' in y:
            meetings=lambda t:set(re.findall(r'\b(\d+)(?:st|nd|rd|th)\b',t))
            if not (meetings(x) and meetings(y) and meetings(x)!=meetings(y)):return True
    if a.item.source==b.item.source or a.category!=b.category:
        return False
    # Cross-exchange copy with an explicitly named partnership counterparty,
    # after stripping only boilerplate. Do not merge merely by company/category.
    if a.category=='Business agreement / partnership':
        def partner(t):
            m=re.search(r'\bstrategic partnership with (.+?)(?: as per enclosed letter| as per attached letter|$)',t)
            return m.group(1).strip() if m else ''
        if partner(x) and len(partner(x).split())>=2 and partner(x)==partner(y):
            return True
    # Generic notices could be separate contracts: fuzzy merge only detailed
    # text with identical explicit numeric tokens, including customer details.
    if min(len(x.split()),len(y.split()))<8 or not numbers(x) or numbers(x)!=numbers(y):
        return False
    sx,sy=set(x.split()),set(y.split())
    return len(sx&sy)/max(1,len(sx|sy))>=0.80 and SequenceMatcher(None,x,y).ratio()>=0.86

def encode(event):
    d=asdict(event)
    d["item"]["published"]=event.item.published.isoformat()
    return json.dumps(d,ensure_ascii=False)

def decode(payload):
    d=json.loads(payload)
    d["item"]["published"]=datetime.fromisoformat(d["item"]["published"])
    d["item"]=Item(**d["item"])
    d["amount_mentions"]=tuple(d["amount_mentions"])
    d["filing_mentions"]=tuple(d.get("filing_mentions",[]))
    d["alternate_links"]=tuple(tuple(x) for x in d.get("alternate_links",[]))
    return Event(**d)

class Store:
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True,exist_ok=True)
        self.db=sqlite3.connect(path)
        self.db.execute("""CREATE TABLE IF NOT EXISTS events (
          key TEXT PRIMARY KEY, company TEXT, category TEXT, published TEXT,
          signature TEXT, payload TEXT, sent_at TEXT)""")
        self.db.execute("CREATE INDEX IF NOT EXISTS event_signature ON events(company, category, signature)")
        self.db.execute("CREATE TABLE IF NOT EXISTS seen_aliases (key TEXT PRIMARY KEY, canonical_key TEXT)")
        self.db.execute("CREATE TABLE IF NOT EXISTS runs (at TEXT PRIMARY KEY, payload TEXT)")
        self.db.commit()
    def known(self,key):
        return bool(self.db.execute("SELECT 1 FROM events WHERE key=? UNION ALL SELECT 1 FROM seen_aliases WHERE key=?",(key,key)).fetchone())
    def duplicate(self,event):
        start=(event.item.published-timedelta(minutes=30)).isoformat()
        end=(event.item.published+timedelta(minutes=30)).isoformat()
        for key,payload in self.db.execute("SELECT key,payload FROM events WHERE company=? AND category=? AND published BETWEEN ? AND ?",
                                           (norm(event.company),event.category,start,end)):
            prior=decode(payload)
            if same_notice(event,prior):
                return key,prior
        return None
    def add(self,event):
        from dataclasses import replace
        if self.known(event.key):
            return False
        dup=self.duplicate(event)
        if dup:
            key,prior=dup
            # Preserve the canonical ID and send history; retain a second direct source.
            links=list(prior.alternate_links)
            if event.item.direct_link and event.item.url!=prior.item.url:
                if (event.item.source,event.item.url) not in links:
                    links.append((event.item.source,event.item.url))
            if event.item.direct_link and not prior.item.direct_link:
                prior=replace(prior,item=event.item)
                links=[x for x in links if x[1]!=event.item.url]
            if event.order_value_text and not prior.order_value_text:
                prior=replace(prior,order_value_text=event.order_value_text,
                              order_value_crore=event.order_value_crore,value_source=event.value_source)
            prior=replace(prior,alternate_links=tuple(links[:3]))
            self.db.execute("UPDATE events SET payload=? WHERE key=?",(encode(prior),key))
            self.db.execute("INSERT OR IGNORE INTO seen_aliases VALUES (?,?)",(event.key,key))
            self.db.commit()
            return False
        self.db.execute("INSERT OR IGNORE INTO events VALUES (?,?,?,?,?,?,NULL)",
                        (event.key,norm(event.company),event.category,event.item.published.isoformat(),
                         core(event),encode(event)))
        self.db.commit()
        return True
    def pending(self,start,end,min_priority=2,companies=None):
        result=[]
        for payload, in self.db.execute("SELECT payload FROM events WHERE sent_at IS NULL AND published>=? AND published<=?",
                                       (start.isoformat(),end.isoformat())):
            e=decode(payload)
            if companies is not None:
                fresh=classify(e.item,companies,min_priority)
                if not fresh:continue
                from dataclasses import replace
                e=replace(e,company=fresh.company,symbol=fresh.symbol,sector=fresh.sector,category=fresh.category,sentiment=fresh.sentiment,priority=fresh.priority)
            if e.priority>=min_priority:
                result.append(e)
        return sorted(result,key=lambda e:(e.priority,e.item.published),reverse=True)
    def mark_sent(self,keys):
        self.db.executemany("UPDATE events SET sent_at=? WHERE key=?",
                            [(datetime.now(timezone.utc).isoformat(),k) for k in keys])
        self.db.commit()
    def prune(self,before):
        self.db.execute("DELETE FROM events WHERE published < ?",(before.isoformat(),))
        self.db.execute("DELETE FROM seen_aliases WHERE canonical_key NOT IN (SELECT key FROM events)")
        self.db.execute("DELETE FROM runs WHERE at < ?",(before.isoformat(),))
        self.db.commit()
    def record_run(self,when,reports,totals):
        self.db.execute("INSERT OR REPLACE INTO runs VALUES (?,?)",(when.isoformat(),
                        json.dumps({"sources":reports,"totals":totals},default=str)))
        self.db.commit()
    def remap(self,companies):
        from dataclasses import replace
        updated=0
        for key,payload in self.db.execute("SELECT key,payload FROM events").fetchall():
            e=decode(payload)
            if e.sector!="Sector unclassified":
                continue
            company,symbol,sector=companies.identify(e.item)
            if sector!="Sector unclassified":
                e=replace(e,company=company,symbol=symbol,sector=sector)
                self.db.execute("UPDATE events SET company=?,payload=? WHERE key=?",(norm(company),encode(e),key))
                updated+=1
        self.db.commit()
        return updated
    def summary(self):
        rows=self.db.execute("SELECT sent_at,payload FROM events").fetchall()
        by_sector={}
        pending=sent=0
        unknown=set()
        for when,payload in rows:
            e=decode(payload)
            if e.sector=="Sector unclassified": unknown.add(e.company)
            by_sector[e.sector]=by_sector.get(e.sector,0)+1
            if when: sent+=1
            else: pending+=1
        runs=self.db.execute("SELECT at,payload FROM runs ORDER BY at DESC LIMIT 5").fetchall()
        return {"retained":len(rows),"sent":sent,"pending":pending,"sectors":by_sector,"unclassified":sorted(unknown),
                "recent_runs":[{"at":t,**json.loads(p)} for t,p in runs]}
    def close(self):
        self.db.close()
