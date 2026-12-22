"""Explicit previous-close validation for Upstox full market quotes V3."""
from .market_data import number

def previous_close(row,official,price):
    explicit=number(row.get('prev_close_price'))
    if explicit is not None and explicit>0:
        prev=explicit
    else:
        change=number(row.get('net_change'))
        if change is None:return None,'missing prev_close_price/net_change'
        prev=price-change
    if prev<=0 or abs(prev/official-1)>.01:
        return None,'previous-close mismatch (corporate action or missing session)'
    return prev,None

def suspect_flat(moves):
    # A large liquid sample almost entirely at representative prior close is
    # a data-integrity anomaly, not proof the market is flat.
    moves=list(moves)
    return len(moves)>=30 and sum(abs(m)<=.05 for m in moves)/len(moves)>=.95
