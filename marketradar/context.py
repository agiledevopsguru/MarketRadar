"""Transparent sector breadth and cached filing-tone context."""
from types import SimpleNamespace
from collections import Counter
from .technical import market_context

def completed_context(bars,sector_of,minimum=10):
    universe={i:b for i,b in bars.items() if b.turnover_cr>=minimum}
    quotes={i:SimpleNamespace(bar=b,move=(b.close/b.previous-1)*100) for i,b in universe.items()}
    return market_context(quotes,universe,sector_of)

def describe(row):
    med='N/A' if row.median_move is None else f'{row.median_move:+.2f}%'
    return f'{row.mood} | ↑{row.up} ↓{row.down} ={row.flat} | median {med} | {row.covered}/{row.total}'

def context_blocks(market,sectors,events):
    blocks=['Liquid NSE equity breadth (equal-weight sample, not Nifty/Sensex):\n'+describe(market)]
    if sectors:
        verified=[(s,v) for s,v in sectors.items() if v.mood!='Insufficient coverage']
        sorted_sectors=sorted(verified,key=lambda pair:pair[1].median_move,reverse=True)
        if sorted_sectors:
            chosen=sorted_sectors[:3]+[x for x in sorted_sectors[-3:] if x not in sorted_sectors[:3]]
            blocks.append('Sector breadth — strongest/weakest covered groups\n'+'\n'.join(s+': '+describe(v) for s,v in chosen))
    mapped=sum(v.total for v in sectors.values())
    if market.mood.startswith('Suspect'):
        blocks.append('Sector rankings withheld because the live quote sample is suspicious.')
    else:
        blocks.append(f'Sector mapping: {mapped}/{market.total} eligible equities; unmapped names remain in overall breadth, not sector groups.')
    # Counts reflect cached qualifying classified filings only, not web/social
    # sentiment, a prediction, nor absence of negative news.
    tags=Counter(e.sentiment for group in events.values() for e in group)
    blocks.append('Cached qualifying filing tags (last 96h, not complete news coverage):\n'+
                  (f'Potentially positive {tags["Potentially positive"]} | Negative {tags["Negative"]} | Review {tags["Review"]}' if tags else 'No cached matching filings available; news tone unknown.'))
    return blocks
