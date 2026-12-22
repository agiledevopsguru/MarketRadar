"""Fundamental research gates and separate day-relevance score."""
from dataclasses import dataclass
from datetime import datetime,timedelta
from .fundamental_data import Fundamentals,pct,period_date

@dataclass(frozen=True)
class Quality:
    item: Fundamentals
    quality: int
    daily: int
    reasons: tuple[str,...]
    risks: tuple[str,...]
    kind: str

def capped(v,ceiling=1):
    return max(0,min(ceiling,v))

def rank_quality(s,now,momentum_score=0,catalyst=False,negative=False):
    """Returns (candidate, rejection explanation). No trading recommendation."""
    try:
        age=now-datetime.fromisoformat(s.fetched_at)
    except (ValueError,TypeError):
        return None,'invalid data retrieval timestamp'
    fy=period_date(s.annual_period)
    if age<timedelta():return None,'snapshot retrieval timestamp is in the future'
    if age>timedelta(days=14):return None,'cached financial retrieval older than 14 days'
    if not fy or fy>now.date():return None,'invalid annual statement period'
    if (now.date()-fy).days>550:return None,'annual financial period older than 550 days'
    if negative:
        return None,'recent negative exchange notice; review separately'
    essential=(s.revenue,s.revenue_previous,s.profit,s.profit_previous,s.roe)
    if any(v is None for v in essential):
        return None,'missing annual growth or return metrics'
    if min(s.revenue,s.revenue_previous,s.profit,s.profit_previous)<=0:
        return None,'non-positive revenue/profit or incomparable growth base'
    rev=pct(s.revenue,s.revenue_previous)
    profit=pct(s.profit,s.profit_previous)
    if rev<=0 or profit<=0:return None,"non-positive annual revenue/profit growth"
    growth=10*capped(rev/15)+10*capped(profit/20)
    risks=[];reasons=[f'revenue YoY {rev:+.1f}%',f'profit YoY {profit:+.1f}%']
    if s.model=='unknown': return None,'business/sector classification missing'
    if s.model=='financial':
        # Banks/NBFCs need a different model; never use ROCE or debt/equity
        # rules intended for manufacturing businesses.
        if any(v is None for v in (s.roa,s.pb,s.sector_pb,s.gnpa,s.capital_adequacy)) or min(s.pb,s.sector_pb)<=0:
            return None,'financial-sector risk metrics (ROA, NPA, capital and P/B) incomplete'
        returns=15*capped(s.roe/20)+10*capped(s.roa/2)
        credit=15*capped((5-s.gnpa)/4)+10*capped(s.capital_adequacy/18)
        valuation=20*capped(2-s.pb/s.sector_pb)
        reasons.extend([f'ROA {s.roa:.1f}%',f'GNPA {s.gnpa:.1f}%',f'P/B {s.pb:.1f} vs sector {s.sector_pb:.1f}'])
        if s.gnpa>4: risks.append('elevated reported bad-loan ratio')
    else:
        if any(v is None for v in (s.roce,s.ocf,s.liabilities_assets_pct,s.pe,s.sector_pe)) or min(s.pe,s.sector_pe)<=0:
            return None,'missing ROCE, same-year cash flow, balance sheet or relative valuation'
        if s.ocf<=0 or s.liabilities_assets_pct>=100:
            return None,'non-positive operating cash flow or no positive implied equity'
        if s.roe<12 or s.roce<15:return None,'ROE below 12% or ROCE below 15% (strict research thresholds)'
        if s.pe>s.sector_pe*1.5:return None,'P/E above 1.5x sector (strict research threshold)'
        if s.debt_equity is not None and s.debt_equity>1.5:return None,'debt/equity above 1.5 (strict research threshold)'
        returns=12.5*capped(s.roe/20)+12.5*capped(s.roce/20)
        credit=15*capped(s.ocf/s.profit)+10*capped((100-s.liabilities_assets_pct)/50)
        valuation=20*capped(2-s.pe/s.sector_pe)
        reasons.extend([f'ROE {s.roe:.1f}%, ROCE {s.roce:.1f}%',f'P/E {s.pe:.1f} vs sector {s.sector_pe:.1f}'])
        if s.pe>s.sector_pe*1.5: risks.append('high P/E relative to sector')
        if s.debt_equity is None: risks.append('interest-bearing debt/equity not available; liabilities/assets used')
        elif s.debt_equity>1.5: risks.append('elevated debt/equity')
        if s.roce<12: risks.append('ROCE below 12% review threshold')
    if rev<0 or profit<0: risks.append('annual earnings/revenue contraction')
    quarter=0
    qd=period_date(s.quarter_period)
    if qd and 0<=(now.date()-qd).days<=210 and s.quarter_profit is not None:
        if s.quarter_profit>0: quarter+=4
        if s.quarter_profit_yoy is not None:
            quarter+=3*capped(s.quarter_profit_yoy/15)
        if s.quarter_revenue_yoy is not None:
            quarter+=3*capped(s.quarter_revenue_yoy/10)
        if s.quarter_profit_yoy is None or s.quarter_revenue_yoy is None:
            risks.append('comparable year-ago quarter unavailable')
    else:
        risks.append('recent comparable quarterly data unavailable')
    if age>timedelta(days=3):risks.append('valuation snapshot older than three days')
    quality=round(growth+returns+credit+valuation+quarter)
    if quality<70: return None,'quality heuristic below 70/100'
    daily=round(.75*quality+.15*momentum_score+(10 if catalyst else 0))
    kind='Swing/delivery research' if catalyst else 'Long-term quality research'
    if catalyst: reasons.append('recent potentially positive filing')
    else: risks.append('no matched fresh positive catalyst; not a timing signal')
    return Quality(s,quality,daily,tuple(reasons),tuple(risks),kind),None
