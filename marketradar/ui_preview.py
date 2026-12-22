"""Offline synthetic presentation preview. Optional Telegram send only."""
import argparse
from datetime import datetime,timedelta
from dataclasses import replace
from types import SimpleNamespace as NS
from pathlib import Path
from .feeds import Item,IST
from .classify import classify,CompanyMap
from .presentation import pages,technical_card,momentum_card,fundamental_card,context_cards,live_card
from .telegram import messages,send

def examples(now):
    root=Path(__file__).resolve().parents[1]
    mapping=CompanyMap(root/'config'/'companies.csv')
    # Fictional event text; link to official announcement index, not invented filing.
    index='https://www.nseindia.com/companies-listing/corporate-filings-announcements'
    events=[classify(Item('DEMO','Example Engineering Ltd',
              'Synthetic example: received purchase order worth Rs 250 crore from example customer.',
              index,now,'Example Engineering Ltd',direct_link=False),mapping),
            classify(Item('DEMO','Example Pharma Ltd',
              'Synthetic example: received USFDA approval.',
              index,now,'Example Pharma Ltd',direct_link=False),mapping)]
    events=[replace(e,sector=sector) for e,sector in zip(events,['Infrastructure & Engineering','Pharma & Healthcare']) if e]
    yield from (m for m,_ in messages(events,['DEMO only — fictional examples'],now,'demo',len(events)))
    # The symbol is only used to make the public chart button testable. All
    # prices, indicators, ranks and financial values below are fictional.
    b=NS(symbol='RELIANCE',close=1000.,turnover_cr=50.)
    q=NS(bar=b,price=1011.,move=1.1,stamp=now,spread=.05)
    p=NS(entry=1011.,stop=1006.,target1=1016.,target2=1021.,risk_per_share=5.,quantity=None)
    s=NS(quote=q,plan=p,direction='Bullish',score=88,candle_end=now,
         close=1010.5,level=1010.,relative_volume=2.4,baseline_count=5,
         rsi=63.,atr=4.,ema9=1008.,ema21=1005.,vwap=1004.)
    breadth=NS(mood='Mixed',covered=20,total=20,up=10,down=9,flat=1,median_move=.1)
    title='🧪 MarketRadar | UI PREVIEW — SYNTHETIC DATA'
    footer='Fictional numbers for formatting only. Not a real stock quote, financial statement, setup or trading signal.'
    yield from (m for m,_ in pages(title+'\n⚡ Breakout card',[technical_card(1,s,'Example sector',breadth)],footer))
    moment=NS(bar=b,move_pct=1.8,volume_ratio=2.6,score=85,flags=('synthetic elevated volume',))
    yield from (m for m,_ in pages(title+'\n🌅 Prior-session watchlist',[momentum_card(1,moment,'Example sector')],footer))
    fundamental=NS(sector='Example sector',revenue=1000.,profit=100.,annual_period='EXAMPLE',source='Fictional demo provider',source_url='No real source; mock only',fetched_at=now.isoformat())
    quality=NS(item=fundamental,quality=84,daily=77,kind='Illustrative research',reasons=('Example revenue growth +12%','Example ROE 18%; ROCE 20%'),risks=('Synthetic debt data gap','No real valuation assessment'))
    trend=NS(day=now.date(),count=60,trend='Example trend',ema20=990.,ema50=975.,rsi=55.,atr=12.)
    yield from (m for m,_ in pages(title+'\n💎 Fundamentals card',[fundamental_card(1,quality,b,now.date(),trend,True)],footer))
    live=NS(bar=b,move=1.1,ltp=1011.,turnover=45.,score=81,quote_time=now,warnings=())
    yield from (m for m,_ in pages(title+'\n📈 Live momentum',[live_card(1,live,'Example sector')],footer))
    yield from (m for m,_ in pages(title+'\n📊 Market & sectors',context_cards(breadth,{'Example sector':breadth},{}),footer))

def main():
    p=argparse.ArgumentParser(description='Preview every V4.2 Telegram layout with fictional data')
    p.add_argument('--send',action='store_true',help='Send synthetic preview cards to configured private Telegram bot')
    args=p.parse_args()
    for msg in examples(datetime.now(IST)):
        print('\n'+msg)
        if args.send:send(msg)
    return 0

if __name__=='__main__':raise SystemExit(main())
