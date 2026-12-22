"""Pre-session watchlist from completed NSE daily bars, not live entries."""
from dataclasses import dataclass
from statistics import median
from math import log10
from .market_data import Bar

@dataclass(frozen=True)
class Momentum:
    bar: Bar
    move_pct: float
    volume_ratio: float
    score: int
    flags: tuple[str,...]

def momentum(history,min_turnover=10,min_baseline=4):
    if not history:
        return []
    latest=history[0][1]
    results=[]
    for isin,b in latest.items():
        if b.turnover_cr<min_turnover:
            continue
        prior=[rows[isin].volume for _,rows in history[1:] if isin in rows]
        if len(prior)<min_baseline or median(prior)<=0:
            continue
        relative=b.volume/median(prior)
        move=(b.close/b.previous-1)*100
        if relative<1.2 and abs(move)<2:
            continue
        liquidity=min(20,10*log10(max(1,b.turnover_cr/max(min_turnover,1)))+5)
        volume=min(30,relative*8)
        movement=min(30,abs(move)*5)
        position=(b.close-b.low)/(b.high-b.low) if b.high>b.low else .5
        direction=(position if move>=0 else 1-position)
        score=round(min(100,liquidity+volume+movement+20*direction))
        flags=[]
        if abs(move)>=8: flags.append('large prior move; gap/extension risk')
        if relative>=2: flags.append('elevated volume')
        if abs(move)>=18: flags.append('verify corporate actions/circuit status')
        if b.high==b.low: flags.append('no intraday range')
        results.append(Momentum(b,move,relative,score,tuple(flags)))
    return sorted(results,key=lambda x:(x.score,x.bar.turnover_cr),reverse=True)
