"""Read-only, completed 5-minute candle research and hypothetical risk arithmetic."""
from dataclasses import dataclass
from datetime import datetime,timezone,timedelta,time
from collections import Counter,defaultdict
from concurrent.futures import ThreadPoolExecutor
from statistics import median
from math import floor,ceil,isfinite
from .feeds import IST
from .market_data import number
from .live import in_session
from .upstox import Upstox,APIError,AuthError
from .quotecheck import previous_close,suspect_flat

STEP=timedelta(minutes=5)
OPEN=time(9,15)
CLOSE=time(15,30)

@dataclass(frozen=True)
class Candle:
    at: datetime
    open:float
    high:float
    low:float
    close:float
    volume:float

def parse_candles(rows,now,days):
    """Normalize reverse-order provider data; skip incomplete/ineligible bars."""
    allowed=set(days); indexed={};bad=set()
    for row in rows:
        try:
            at=datetime.fromisoformat(row[0])
            if at.tzinfo is None:continue
            at=at.astimezone(IST)
            if at.date() not in allowed or not OPEN<=at.time()<CLOSE or at.minute%5 or at.second or at.microsecond or at+STEP>now:
                continue
            o,h,l,c,v=[number(x) for x in row[1:6]]
            if len(row)<6 or any(x is None for x in (o,h,l,c,v)) or min(o,h,l,c)<=0 or v<0 or not l<=min(o,c)<=max(o,c)<=h:continue
            item=Candle(at,o,h,l,c,v)
            if at in indexed and indexed[at]!=item:bad.add(at)
            indexed[at]=item
        except (TypeError,ValueError,IndexError,OverflowError):continue
    return sorted((c for at,c in indexed.items() if at not in bad),key=lambda c:c.at)

def session_contiguous(candles,day,expected):
    start=datetime.combine(day,OPEN,IST)
    return len(candles)==expected and all(c.at==start+i*STEP for i,c in enumerate(candles))

def ema(values,n):
    if len(values)<n:return None
    value=sum(values[:n])/n
    for x in values[n:]:value+=(x-value)*2/(n+1)
    return value

def wilder(values,n):
    if len(values)<n:return None
    value=sum(values[:n])/n
    for x in values[n:]:value=(value*(n-1)+x)/n
    return value

def rsi(values,n=14):
    changes=[b-a for a,b in zip(values,values[1:])]
    gain=wilder([max(0,x) for x in changes],n)
    loss=wilder([max(0,-x) for x in changes],n)
    if gain is None or loss is None:return None
    if loss==0:return 50. if gain==0 else 100.
    return 100-100/(1+gain/loss)

def atr(candles,n=14):
    ranges=[max(b.high-b.low,abs(b.high-a.close),abs(b.low-a.close)) for a,b in zip(candles,candles[1:])]
    return wilder(ranges,n)

def vwap(candles):
    """Typical-price candle VWAP approximation; not tick-exact."""
    v=sum(c.volume for c in candles)
    return sum((c.high+c.low+c.close)/3*c.volume for c in candles)/v if v else None

@dataclass(frozen=True)
class Quote:
    bar:object
    price:float
    move:float
    traded_value:float
    stamp:datetime
    spread:float|None
    upper:float|None
    lower:float|None
    high:float
    low:float

def parse_quotes(raw,bars,now,audit=None):
    result={}
    if audit is None:audit=Counter()
    if not in_session(now):return result
    for row in raw.values():
        try:
            key=row['instrument_token']
            if not key.startswith('NSE_EQ|'):continue
            isin=key.split('|',1)[1]
            if isin not in bars:continue
            b=bars[isin]
            stamp=datetime.fromtimestamp(float(row['last_trade_time'])/1000,timezone.utc)
            if stamp.astimezone(IST).date()!=now.astimezone(IST).date() or not -15<=(now-stamp).total_seconds()<=180:
                audit['stale/wrong-date trade']+=1;continue
            ohlc=row['ohlc']
            p,h,l,v,a=[number(x) for x in (row.get('last_price'),ohlc.get('high'),ohlc.get('low'),row.get('volume'),row.get('average_price'))]
            if any(x is None or x<=0 for x in (p,h,l,v,a)) or not l<=p<=h:
                audit['invalid live price/range/volume']+=1;continue
            prev,why=previous_close(row,b.close,p)
            if why:
                audit[why]+=1;continue
            spread=None
            try:
                bid=row['depth']['buy'][0];ask=row['depth']['sell'][0]
                bp,ap,bq,aq=map(number,(bid['price'],ask['price'],bid['quantity'],ask['quantity']))
                if all(x is not None and x>0 for x in (bp,ap,bq,aq)) and bp<=ap:spread=100*(ap-bp)/p
            except (TypeError,KeyError,IndexError):pass
            result[isin]=Quote(b,p,(p/prev-1)*100,v*a/1e7,stamp,spread,number(row.get('upper_circuit_limit')),number(row.get('lower_circuit_limit')),h,l)
        except (TypeError,KeyError,ValueError,OverflowError,OSError,AttributeError):audit['unparseable quote']+=1
    return result

@dataclass(frozen=True)
class Breadth:
    total:int
    covered:int
    up:int
    down:int
    flat:int
    median_move:float|None
    mood:str

def breadth(quotes,target,minimum=5):
    moves=[q.move for q in quotes]
    n=len(moves);up=sum(m>.05 for m in moves);down=sum(m<-.05 for m in moves)
    if n<minimum or not target or n/target<.6:mood='Insufficient coverage'
    elif up/n>=.6:mood='Advancing'
    elif down/n>=.6:mood='Declining'
    else:mood='Mixed'
    return Breadth(target,n,up,down,n-up-down,median(moves) if moves else None,mood)

def market_context(quotes,universe,sector_of):
    """Use all fresh liquid quotes, not only winners; unknown sector kept separate."""
    expected=Counter(sector_of(b) for b in universe.values())
    observed=defaultdict(list)
    for q in quotes.values():observed[sector_of(q.bar)].append(q)
    market=breadth(list(quotes.values()),len(universe),minimum=30)
    sectors={s:breadth(observed[s],n) for s,n in expected.items() if s!='Sector unclassified'}
    return market,sectors

@dataclass(frozen=True)
class RiskPlan:
    entry:float
    stop:float
    target1:float
    target2:float
    risk_per_share:float
    quantity:int|None

def model_levels(direction,level,latest,atr_value,price,capital=None,risk_budget=None):
    """Scenario geometry only; no forecast, tick-size assumption or live order."""
    if direction not in ('Bullish','Bearish') or not all(isfinite(x) and x>0 for x in (level,atr_value,price)):return None
    if direction=='Bullish':
        # Observed quote is model reference, not a fill. Reject chased breakouts.
        if not level<price<=level+.75*atr_value:return None
        entry=round(price,2)
        stop=floor(min(level-.25*atr_value,latest.low-.1*atr_value)*100)/100
        risk=entry-stop
        if risk<=0 or not .0025<=risk/entry<=.02:return None
        t1=ceil((entry+risk)*100)/100;t2=ceil((entry+2*risk)*100)/100
    else:
        if not level-.75*atr_value<=price<level:return None
        entry=round(price,2)
        stop=ceil(max(level+.25*atr_value,latest.high+.1*atr_value)*100)/100
        risk=stop-entry
        if risk<=0 or not .0025<=risk/entry<=.02:return None
        t1=floor((entry-risk)*100)/100;t2=floor((entry-2*risk)*100)/100
    if min(entry,stop,t1,t2)<=0:return None
    qty=None
    if capital is not None and risk_budget is not None:
        qty=max(0,min(floor(capital/entry),floor(risk_budget/risk)))
    return RiskPlan(entry,stop,t1,t2,risk,qty)

@dataclass(frozen=True)
class Setup:
    quote:Quote
    direction:str
    close:float
    candle_end:datetime
    level:float
    ema9:float
    ema21:float
    rsi:float
    atr:float
    vwap:float
    relative_volume:float
    baseline_count:int
    plan:RiskPlan
    score:int

def assess(q,rows_today,rows_history,history,now,*,direction='long',capital=None,risk_budget=None):
    day=now.astimezone(IST).date()
    today=parse_candles(rows_today,now,[day])
    expected=min(75,int((now.astimezone(IST)-datetime.combine(day,OPEN,IST))//STEP))
    if expected<5 or not session_contiguous(today,day,expected):return None,'missing/future/stale or non-contiguous current candles'
    prior_dates=[d for d,_ in history[:5]]
    parsed=parse_candles(rows_history,now,prior_dates)
    by_day=defaultdict(list)
    for c in parsed:by_day[c.at.date()].append(c)
    verified=[]
    for d,bars in history[:5]:
        cs=by_day[d];bar=bars.get(q.bar.isin)
        if bar and session_contiguous(cs,d,75) and abs(cs[-1].close/bar.close-1)<=.01:
            verified.append((d,cs))
    if len(verified)<3 or verified[0][0]!=prior_dates[0]:return None,'insufficient verified historical sessions / possible price adjustment'
    # Warm indicators on contiguous previous full session and current session only.
    warm=verified[0][1]+today
    prices=[c.close for c in warm]
    e9=ema(prices,9);e21=ema(prices,21);r=rsi(prices);a=atr(warm);w=vwap(today)
    if None in (e9,e21,r,a,w) or a<=0:return None,'insufficient indicator inputs'
    c=today[-1];prev=today[-2];idx=len(today)-1
    if q.stamp<c.at+STEP or not -15<=(now-q.stamp).total_seconds()<=180:
        return None,'quote timestamp does not confirm completed breakout candle' 
    baselines=[cs[idx].volume for _,cs in verified if cs[idx].volume>0]
    if len(baselines)<3:return None,'insufficient matched-time volume'
    rv=c.volume/median(baselines)
    if rv<1.5:return None,'matched-time volume below 1.5x'
    # Confirmation is a completed five-minute close above/below both opening
    # range and previous up-to-six complete bars. No use of partial candles.
    preceding=today[max(0,idx-6):idx]
    high=max(x.high for x in today[:3]+preceding)
    low=min(x.low for x in today[:3]+preceding)
    if direction in ('long','both') and prev.close<=high<c.close and c.close>w and e9>e21 and 50<=r<=78:
        side='Bullish';level=high
    elif direction in ('short','both') and prev.close>=low>c.close and c.close<w and e9<e21 and 22<=r<=50:
        side='Bearish';level=low
    else:return None,'no aligned completed-candle breakout'
    if abs(q.move)>=8:return None,'extended session move'
    if q.spread is None or q.spread>.30:return None,'missing/wide bid-ask spread'
    if q.upper is None or q.lower is None or not 0<q.lower<q.price<q.upper:return None,'price band unavailable/at circuit'
    plan=model_levels(side,level,c,a,q.price,capital,risk_budget)
    if not plan:return None,'quote outside breakout zone or model risk bounds'
    if not q.lower<min(plan.stop,plan.target2)<max(plan.stop,plan.target2)<q.upper:return None,'model levels exceed reported price bands'
    score=round(min(100,40+min(25,rv*8)+min(20,abs(q.move)*5)+15*(1-q.spread/.30)))
    return Setup(q,side,c.close,c.at+STEP,level,e9,e21,r,a,w,rv,len(baselines),plan,score),None

def collect_quotes(api,universe):
    raw={};errors=[]
    keys=list(universe)
    for i in range(0,len(keys),100):
        try:raw.update(api.quotes(keys[i:i+100]))
        except AuthError as exc:errors.append(str(exc));break
        except APIError as exc:errors.append(str(exc))
    return raw,errors

def technical_scan(history,sector_of,min_turnover=10,budget=20,symbols=(),direction='long',capital=None,risk_budget=None,events=None):
    bars=history[0][1]
    universe={i:b for i,b in bars.items() if b.turnover_cr>=min_turnover}
    api=Upstox()
    raw,errors=collect_quotes(api,universe)
    now=datetime.now(timezone.utc)
    audit=Counter()
    quotes=parse_quotes(raw,universe,now,audit)
    audit['missing provider quote']=max(0,len(universe)-len(raw))
    errors.append(f'Quote audit (V3): returned {len(raw)}/{len(universe)}, accepted {len(quotes)}; '+ '; '.join(f'{k}: {v}' for k,v in audit.items() if v))
    market,sectors=market_context(quotes,universe,sector_of)
    if suspect_flat(q.move for q in quotes.values()):
        from dataclasses import replace
        market=replace(market,mood='Suspect quote data — near-uniform flat prices')
        return [],market,{},0,0,Counter({'market data integrity guard':1}),errors,now
    chosen_symbols={s.upper() for s in symbols}
    ranked=[]
    stats=Counter()
    for q in quotes.values():
        if chosen_symbols and q.bar.symbol not in chosen_symbols:continue
        if q.traded_value<min_turnover:stats['prefilter: low traded value']+=1;continue
        if (direction=='long' and q.move<.5) or (direction=='short' and q.move>-.5):stats['prefilter: direction / move below 0.5%']+=1;continue
        if abs(q.move)<.5 or abs(q.move)>=8:stats['prefilter: move too small or extended']+=1;continue
        if q.spread is None or q.spread>.30:stats['prefilter: missing/wide spread']+=1;continue
        pos=(q.price-q.low)/(q.high-q.low) if q.high>q.low else .5
        strength=pos if q.move>0 else 1-pos
        if strength<.5:stats['prefilter: weak range position']+=1;continue
        ranked.append((abs(q.move)+2*strength,q))
    ranked.sort(key=lambda x:(x[0],x[1].traded_value),reverse=True)
    shortlist=[q for _,q in ranked[:budget]]
    results=[]
    def one(q):
        try:
            historical=api.candles(q.bar.isin,start=history[min(4,len(history)-1)][0],end=history[0][0])
            current=api.candles(q.bar.isin)
            return q,historical,current,None
        except AuthError as exc:return q,None,None,str(exc)
        except APIError as exc:return q,None,None,str(exc)
    if shortlist and len(history)>=3:
        with ThreadPoolExecutor(max_workers=3) as pool:
            available=list(pool.map(one,shortlist))
        # Requote after downloads so model reference isn't an old prefilter price.
        fresh_raw,more=collect_quotes(api,{q.bar.isin:q.bar for q in shortlist})
        errors+=more;now=datetime.now(timezone.utc)
        refreshed=parse_quotes(fresh_raw,universe,now)
        for old,hist,current,err in available:
            if err:stats[err]+=1;continue
            q=refreshed.get(old.bar.isin)
            if not q:stats['no fresh second quote']+=1;continue
            if events and any(e.sentiment=='Negative' for e in events.get(q.bar.symbol,[])):
                stats['recent negative filing; excluded']+=1;continue
            setup,reason=assess(q,current,hist,history,now,direction=direction,capital=capital,risk_budget=risk_budget)
            if setup:results.append(setup)
            else:stats[reason]+=1
    elif shortlist:stats['fewer than 3 complete NSE historical sessions']+=len(shortlist)
    results.sort(key=lambda s:(s.score,s.quote.traded_value),reverse=True)
    return results,market,sectors,len(ranked),len(shortlist),stats,errors,now

@dataclass(frozen=True)
class SwingTrend:
    day:object
    count:int
    ema20:float
    ema50:float
    rsi:float
    atr:float
    trend:str

def swing_trend(rows,bar):
    seen={};bad=set()
    for row in rows:
        try:
            at=datetime.fromisoformat(row[0])
            if at.tzinfo is None:continue
            at=at.astimezone(IST)
            day=at.date()
            if day>bar.day or day<bar.day-timedelta(days=150):continue
            o,h,l,c,v=[number(x) for x in row[1:6]]
            if any(x is None for x in (o,h,l,c,v)) or min(o,h,l,c)<=0 or v<0 or not l<=min(o,c)<=max(o,c)<=h:continue
            x=Candle(at,o,h,l,c,v)
            if day in seen and seen[day]!=x:bad.add(day)
            seen[day]=x
        except (IndexError,TypeError,ValueError):continue
    if bad:return None
    cs=[seen[d] for d in sorted(seen)]
    if len(cs)<50 or cs[-1].at.date()!=bar.day or abs(cs[-1].close/bar.close-1)>.005:return None
    if any((b.at.date()-a.at.date()).days>7 for a,b in zip(cs,cs[1:])):return None
    clos=[c.close for c in cs];e20=ema(clos,20);e50=ema(clos,50)
    trend='Price above EMA20/50; EMA20 above EMA50' if clos[-1]>e20>e50 else 'Price below EMA20/50; EMA20 below EMA50' if clos[-1]<e20<e50 else 'Mixed daily trend'
    return SwingTrend(bar.day,len(cs),e20,e50,rsi(clos),atr(cs),trend)

def swing_context(bars):
    api=Upstox()
    def one(b):
        try:
            return b.isin,swing_trend(api.daily_candles(b.isin,b.day-timedelta(days=120),b.day),b),None
        except APIError as exc:return b.isin,None,str(exc)
    found={};errors=set()
    with ThreadPoolExecutor(max_workers=3) as pool:
        for isin,trend,err in pool.map(one,bars):
            if trend:found[isin]=trend
            if err:errors.add(err)
    return found,sorted(errors)
