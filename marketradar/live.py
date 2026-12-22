"""Intraday quote snapshots; no order calls, trade triggers or price forecasts."""
from dataclasses import dataclass
from datetime import datetime,timezone,timedelta,time
from math import log10
from .market_data import number
from .quotecheck import previous_close,suspect_flat
from .feeds import IST
from .upstox import Upstox,APIError,AuthError

@dataclass(frozen=True)
class LiveCandidate:
    bar: object
    ltp: float
    move: float
    turnover: float
    quote_time: datetime
    score: int
    warnings: tuple[str,...]

def in_session(now):
    local=now.astimezone(IST)
    return local.weekday()<5 and time(9,15)<=local.time()<=time(15,30)

def rank_live(quotes,bars,now,min_turnover=10):
    if not in_session(now):return [],0
    results=[];valid=set();moves=[]
    local=now.astimezone(IST)
    for raw in quotes.values():
        if not isinstance(raw,dict):continue
        key=raw.get('instrument_token','')
        if not isinstance(key,str) or not key.startswith('NSE_EQ|'):continue
        isin=key.split('|',1)[1]
        if isin not in bars or isin in valid:continue
        b=bars[isin]
        try:
            stamp=datetime.fromtimestamp(float(raw['last_trade_time'])/1000,timezone.utc)
            if stamp.astimezone(IST).date()!=local.date() or not -30<=(now-stamp).total_seconds()<=900:continue
            q=raw['ohlc']
            ltp,lo,hi,vol,avg=[number(x) for x in (raw.get('last_price'),q.get('low'),q.get('high'),raw.get('volume'),raw.get('average_price'))]
            if any(x is None or x<=0 for x in (ltp,lo,hi,vol,avg)) or not lo<=ltp<=hi:continue
            prev,why=previous_close(raw,b.close,ltp)
            if why:continue
            valid.add(isin)
            turnover=vol*avg/1e7
            move=(ltp/prev-1)*100
            moves.append(move)
            if turnover<min_turnover or abs(move)<1.5:continue
            position=(ltp-lo)/(hi-lo) if hi>lo else .5
            direction=position if move>=0 else 1-position
            score=round(min(100,min(35,abs(move)*7)+min(35,10+15*log10(max(turnover,1)/max(min_turnover,1)))+30*direction))
            flags=[]
            if abs(move)>=8:flags.append('large move; extension/circuit risk')
            if hi==lo:flags.append('no range; check tradability')
            results.append(LiveCandidate(b,ltp,move,turnover,stamp,score,tuple(flags)))
        except (KeyError,TypeError,ValueError,OverflowError,OSError):continue
    if suspect_flat(moves):return [],0
    return sorted(results,key=lambda x:(x.score,x.turnover),reverse=True),len(valid)

def fetch_live(bars,now,min_turnover=10):
    # Start with liquid prior-session securities. The screen's coverage is
    # explicitly reported; new previously illiquid breakouts may be missed.
    universe={i:b for i,b in bars.items() if b.turnover_cr>=min_turnover}
    keys=list(universe);quotes={};errors=[]
    api=Upstox()
    for offset in range(0,len(keys),100):
        try:quotes.update(api.quotes(keys[offset:offset+100]))
        except AuthError as exc:
            errors.append(str(exc));break
        except APIError as exc:errors.append(str(exc))
    # Timestamp at end of retrieval, not before the network scan.
    finished=datetime.now(timezone.utc)
    ranked,fresh=rank_live(quotes,universe,finished,min_turnover)
    return ranked,fresh,len(universe),errors,finished
