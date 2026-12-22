"""Telegram-native mobile-first cards. No signal calculations or API requests."""
import re
from dataclasses import dataclass
from html import escape
from urllib.parse import urlsplit,quote
from .feeds import IST

RULE="━━━━━━━━━━━━━━━━━━━━"
PAGE_LIMIT=3200
MAX_CARDS=5

def units(s):return len(s.encode('utf-16-le'))//2

def safe_url(url):
    if not isinstance(url,str) or len(url)>1200 or any(c.isspace() or ord(c)<32 for c in url):return None
    try:
        u=urlsplit(url)
        return url if u.scheme=='https' and u.hostname and not u.username and not u.password else None
    except ValueError:return None

def chart_url(symbol):
    # Only known NSE ticker inputs, not free-text company names or URLs.
    if isinstance(symbol,str) and re.fullmatch(r'[A-Z0-9][A-Z0-9_-]{0,29}',symbol):
        return 'https://in.tradingview.com/symbols/NSE-'+quote(symbol,safe='')+'/'
    return None

@dataclass(frozen=True)
class Action:
    label:str
    url:str

@dataclass(frozen=True)
class Block:
    plain:str
    html:str
    actions:tuple[Action,...]=()
    group:str=''
    key:str=''

class Message(str):
    """Plain terminal preview plus independently escaped Telegram HTML."""
    def __new__(cls,plain,html,keyboard=(),visible=None):
        obj=super().__new__(cls,plain)
        obj.html=html
        obj.keyboard=keyboard
        obj.visible=visible if visible is not None else plain
        return obj

class Card:
    """Build escaped text/formatting in parallel, with explicit safe URL actions."""
    def __init__(self,heading='',subtitle='',group='',key=''):
        self.plain=[];self.html=[];self.actions=[];self.group=group;self.key=key
        if heading:self.bold(heading)
        if subtitle:self.italic(subtitle)
    def text(self,s):
        s=str(s)
        self.plain.append(s);self.html.append(escape(s))
        return self
    def bold(self,s):
        s=str(s);self.plain.append(s);self.html.append('<b>'+escape(s)+'</b>');return self
    def italic(self,s):
        s=str(s);self.plain.append(s);self.html.append('<i>'+escape(s)+'</i>');return self
    def field(self,label,value):
        label=str(label);value=str(value)
        self.plain.append(label+': '+value)
        self.html.append('<b>'+escape(label)+':</b> '+escape(value));return self
    def table(self,pairs):
        # Narrow 2-column monospace block; avoids wide mobile tables.
        rows=[(str(k),str(v)) for k,v in pairs]
        width=max((len(k) for k,_ in rows),default=0)
        text='\n'.join(f'{k:<{width}}  {v}' for k,v in rows)
        self.plain.append(text);self.html.append('<pre>'+escape(text)+'</pre>');return self
    def link(self,label,url):
        if safe_url(url):
            self.plain.append(str(label)+': '+url)
            self.html.append('<a href="'+escape(url,quote=True)+'">'+escape(str(label))+'</a>')
        return self
    def provenance(self,text,compact):
        self.plain.append(str(text));self.html.append('<i>'+escape(str(compact))+'</i>');return self
    def action(self,label,url):
        if safe_url(url):
            action=Action(str(label)[:48],url)
            if action not in self.actions:self.actions.append(action)
        return self
    def build(self):
        return Block('\n'.join(self.plain),'\n'.join(self.html),tuple(self.actions[:2]),self.group,self.key)

def prose(text):
    """For diagnostics/status summaries; no markup from data is trusted."""
    # Long untrusted provider notices cannot become Telegram HTML.
    return Card().text(text).build()

def _render(title,blocks,footer,page,total,extra_actions=()):
    headings=title.splitlines()
    text='\n'.join(headings)
    html='<b>'+escape(headings[0] if headings else '')+'</b>'
    if len(headings)>1:html+='\n'+escape('\n'.join(headings[1:]))
    stamp=f'📄 {page}/{total}'
    text+='\n'+stamp;html+='\n<i>'+stamp+'</i>'
    group=None; keyboard=[];links=[]
    for i,b in enumerate(blocks):
        text+='\n\n'+RULE+'\n';html+='\n\n'+RULE+'\n'
        if b.group and b.group!=group:
            text+='📂 '+b.group.upper()+'\n'
            html+='<b>📂 '+escape(b.group.upper())+'</b>\n'
        group=b.group
        text+=b.plain;html+=b.html
        if b.actions:
            keyboard.append(tuple({'text':a.label,'url':a.url} for a in b.actions))
            links.extend(a.label+': '+a.url for a in b.actions)
    if extra_actions:
        actions=[a for a in extra_actions if safe_url(a.url)]
        if actions:
            keyboard.append(tuple({'text':a.label,'url':a.url} for a in actions))
            links.extend(a.label+': '+a.url for a in actions)
    if footer.strip():
        text+='\n\n'+footer.strip();html+='\n\n<i>'+escape(footer.strip())+'</i>'
    preview=text+('\n\nLinks:\n'+'\n'.join(links) if links else '')
    return Message(preview,html,tuple(keyboard),text)

def pages(title,blocks,footer,limit=PAGE_LIMIT,max_cards=MAX_CARDS,extra_actions=()):
    """Yield (rich Message, keys) with repeated context and exact page delivery IDs."""
    blocks=[b if isinstance(b,Block) else prose(b) for b in blocks]
    if not blocks:blocks=[prose('No qualifying data available.')]
    groups=[];current=[]
    for b in blocks:
        trial=_render(title,current+[b],footer,999,999,extra_actions)
        if current and (len(current)>=max_cards or units(trial)>limit):
            groups.append(current);current=[]
        trial=_render(title,[b],footer,999,999,extra_actions)
        if units(trial)>limit:
            # Source links can be long. Keep the actual Telegram content and
            # URL buttons intact; first omit terminal-only URL expansion.
            if units(trial.visible)>limit:
                raise ValueError('Presentation block exceeds safe Telegram page size')
        current.append(b)
    if current:groups.append(current)
    for i,group in enumerate(groups,1):
        msg=_render(title,group,footer,i,len(groups),extra_actions)
        if units(msg)>limit:
            msg=Message(msg.visible,msg.html,msg.keyboard,msg.visible)
        if units(msg.visible)>limit:raise ValueError('Telegram page exceeds safe character budget')
        yield msg,[b.key for b in group if b.key]

def mood_icon(s):
    s=s.casefold()
    return '🟢' if 'advancing' in s or 'bullish' in s else '🔴' if 'declining' in s or 'bearish' in s else '⚪' if s=='mixed' else '⚠️'

def price(x):return f'₹{x:,.2f}'

def technical_card(rank,s,sector,sector_context=None,filing=None):
    q=s.quote;p=s.plan;symbol=q.bar.symbol
    c=Card(f'{rank}. {mood_icon(s.direction)} {symbol}  |  {s.direction.upper()} BREAKOUT',sector)
    c.field('🔎 Review score',f'{s.score}/100')
    c.field('📍 Live quote',f'{price(q.price)}  ({q.move:+.2f}%) • {q.stamp.astimezone(IST):%H:%M:%S} IST')
    c.field('🕯️ Closed 5m candle',f'{s.candle_end.astimezone(IST):%H:%M} IST • {price(s.close)}')
    c.field('Breakout level',price(s.level))
    c.field('📊 Volume',f'{s.relative_volume:.2f}× matched 5m median ({s.baseline_count} sessions)')
    c.text(f'RSI14 {s.rsi:.1f}  •  ATR14 {price(s.atr)}')
    c.text(f'EMA9 {price(s.ema9)}  •  EMA21 {price(s.ema21)}')
    c.text(f'Candle VWAP ≈ {price(s.vwap)}  •  Spread {q.spread:.2f}%')
    c.bold('🎯 Hypothetical levels')
    c.table([('Reference',price(p.entry)),('Invalidation',price(p.stop)),('Target 1R',price(p.target1)),('Target 2R',price(p.target2))])
    c.field('⚠️ Gross model risk',f'{price(p.risk_per_share)}/share (before costs)')
    if p.quantity is not None:c.field('Model size',f'{p.quantity} shares • gross stop scenario {price(p.quantity*p.risk_per_share)}; gaps/costs may increase loss')
    if sector_context:c.field('Sector breadth',f'{mood_icon(sector_context.mood)} {sector_context.mood} ({sector_context.covered}/{sector_context.total})')
    if filing:c.field('📰 Cached filing',filing.category).action(f'📄 {symbol} filing',filing.item.url)
    c.action(f'📈 {symbol} chart',chart_url(symbol))
    return c.build()

def momentum_card(rank,m,sector):
    b=m.bar
    c=Card(f'{rank}. 📈 {b.symbol}',sector)
    c.field('Prior close',f'{price(b.close)}  •  {m.move_pct:+.2f}%')
    c.field('Volume / turnover',f'{m.volume_ratio:.2f}× prior-session median  •  ₹{b.turnover_cr:,.1f} cr')
    c.field('Review score',f'{m.score}/100')
    if m.flags:c.field('⚠️ Flags','; '.join(m.flags))
    c.action(f'📈 {b.symbol} chart',chart_url(b.symbol))
    return c.build()

def live_card(rank,x,sector):
    from .feeds import IST
    b=x.bar
    c=Card(f'{rank}. {"🟢" if x.move>0 else "🔴"} {b.symbol}',sector)
    c.field('Quote',f'{price(x.ltp)}  •  {x.move:+.2f}% vs previous close')
    c.field('Traded value',f'₹{x.turnover:,.1f} cr (estimated)  •  Score {x.score}/100')
    c.field('Last trade',x.quote_time.astimezone(IST).strftime('%H:%M:%S IST'))
    if x.warnings:c.field('⚠️ Flags','; '.join(x.warnings))
    return c.action(f'📈 {b.symbol} chart',chart_url(b.symbol)).build()

def fundamental_card(rank,q,b,latest,trend=None,chart_requested=False,filing=None):
    from datetime import datetime
    from .feeds import IST
    s=q.item
    money=lambda x:'N/A' if x is None else f'₹{x:,.2f} cr'
    c=Card(f'{rank}. 💎 {b.symbol}',f'{s.sector}  •  {q.kind}')
    c.field('Quality / daily review',f'{q.quality}/100  •  {q.daily}/100')
    c.field('Prior close',f'{price(b.close)} ({latest})')
    c.field('Annual period',s.annual_period)
    c.field('Revenue / profit',f'{money(s.revenue)}  •  {money(s.profit)}')
    for reason in q.reasons:c.text('• '+reason)
    if chart_requested:
        if trend:
            c.bold('📉 Daily chart context')
            c.text(f'{trend.trend} ({trend.day}, {trend.count} bars)')
            c.text(f'EMA20 {price(trend.ema20)}  •  EMA50 {price(trend.ema50)}')
            c.text(f'RSI14 {trend.rsi:.1f}  •  ATR14 {price(trend.atr)}')
        else:c.text('⚠️ Daily chart not verified; no invented indicators.')
    c.bold('⚠️ Risks / data gaps')
    for risk in q.risks or ('No scripted risk flag; review filings',):c.text('• '+risk)
    c.italic(f'{s.source} • retrieved {datetime.fromisoformat(s.fetched_at).astimezone(IST):%d %b %Y %H:%M IST}')
    # Upstox authenticated API URLs are provenance, not public chart targets.
    c.provenance('Financial source: '+s.source_url,'Source endpoint: authenticated provider financial statements; see terminal preview for URL.')
    if filing:c.field('📰 Cached filing',filing.category).action(f'📄 {b.symbol} filing',filing.item.url)
    c.action(f'📈 {b.symbol} chart',chart_url(b.symbol))
    return c.build()

def context_cards(market,sectors,events):
    from collections import Counter
    c=Card(f'{mood_icon(market.mood)} {market.mood.upper()}','Liquid NSE equity sample, not Nifty/Sensex')
    median='N/A' if market.median_move is None else f'{market.median_move:+.2f}%'
    c.field('Median move',median)
    c.table([('Advancing',market.up),('Declining',market.down),('Flat',market.flat),('Coverage',f'{market.covered}/{market.total}')])
    cards=[c.build()]
    verified=[(s,v) for s,v in sectors.items() if v.mood!='Insufficient coverage']
    ordered=sorted(verified,key=lambda pair:pair[1].median_move,reverse=True)
    if ordered:
        c=Card('🏭 SECTOR BREADTH','Strongest / weakest covered groups')
        chosen=ordered[:3]+[x for x in ordered[-3:] if x not in ordered[:3]]
        for s,v in chosen:
            c.bold(f'{mood_icon(v.mood)} {s}  {v.median_move:+.2f}%')
            c.text(f'↑{v.up}  ↓{v.down}  ={v.flat}  •  {v.covered}/{v.total} covered')
        cards.append(c.build())
    c=Card('🗂️ DATA COVERAGE & FILING TONE')
    if market.mood.startswith('Suspect'):c.text('Sector rankings withheld: suspicious live quotes.')
    else:c.field('Mapped sectors',f'{sum(v.total for v in sectors.values())}/{market.total}; unknown names remain in overall breadth')
    tags=Counter(e.sentiment for rows in events.values() for e in rows)
    if tags:c.text(f'🟢 Positive {tags["Potentially positive"]}   🔴 Negative {tags["Negative"]}   🟡 Review {tags["Review"]}')
    else:c.text('⚪ No cached qualifying filings; news tone unknown.')
    c.italic('Cached tags, last 96 hours; incomplete news coverage.')
    cards.append(c.build())
    return cards
