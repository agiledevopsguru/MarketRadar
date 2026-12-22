"""Daily independent watchlists; Upstox for private read-only financial research."""
import argparse,os,sqlite3,math
from datetime import datetime,timezone,timedelta
from pathlib import Path
from collections import Counter
from .feeds import IST,Item
from .classify import CompanyMap,classify
from .sectors import refresh_all
from .market_data import load_history,file_url
from .scanner import momentum
from .fundamental_data import FundamentalStore,import_csv,pct
from .upstox import refresh_batch,AuthError,APIError,Upstox
from .quality import rank_quality
from .live import fetch_live,in_session
from .technical import technical_scan,swing_context
from .context import completed_context
from .presentation import (pages,technical_card,momentum_card,live_card,fundamental_card,context_cards,Card,Action)
from .store import decode
from .telegram import send

ROOT=Path(__file__).resolve().parents[1]

def news_overlay(state,now,companies=None):
    if not state.is_file():return {}
    db=sqlite3.connect(f'file:{state.resolve()}?mode=ro',uri=True)
    result={}
    try:
        for raw, in db.execute('SELECT payload FROM events WHERE published>=? AND published<=?',((now-timedelta(hours=96)).isoformat(),now.isoformat())):
            e=decode(raw)
            if companies is not None:
                fresh=classify(e.item,companies)
                if not fresh:continue
                from dataclasses import replace
                e=replace(e,symbol=fresh.symbol,category=fresh.category,priority=fresh.priority,sentiment=fresh.sentiment)
            if not e.symbol or e.priority<2:continue
            result.setdefault(e.symbol,[]).append(e)
    except sqlite3.OperationalError:pass
    finally:db.close()
    return result

def fmt(n,suffix=''):
    return 'N/A' if n is None else f'{n:,.2f}{suffix}'

def chunk(title,blocks,foot,extra_actions=()):
    # Same signal records, native Telegram presentation. Terminal preview
    # remains ordinary text with source/chart links.
    for msg,_ in pages(title,blocks,foot,extra_actions=extra_actions):yield msg

def main(argv=None):
    p=argparse.ArgumentParser(description='MarketRadar daily research watchlists, no auto-trading')
    p.add_argument('mode',choices=['report','refresh','coverage','import-csv','live','technical','sentiment','quote-check'])
    p.add_argument('--state-dir',default=str(ROOT/'.state'))
    p.add_argument('--csv',default=str(ROOT/'config'/'fundamentals.csv'))
    p.add_argument('--symbol',action='append',default=[],help='Restrict refresh to one or several exact NSE symbols')
    p.add_argument('--budget',type=int,default=12,help='Max Upstox company snapshots per refresh (5–6 GETs each)')
    p.add_argument('--refresh',action='store_true',help='Refresh a bounded batch before reporting with the read-only token')
    p.add_argument('--top',type=int,default=10)
    p.add_argument('--min-turnover-cr',type=float,default=10)
    p.add_argument('--swing-technical',action='store_true',help='Add completed daily EMA20/50, RSI14, ATR14 context to visible fundamental candidates using Upstox')
    p.add_argument('--technical-budget',type=int,default=20,help='Max intraday candidates to inspect with historical + live candles (1–40)')
    p.add_argument('--direction',choices=['long','short','both'],default='long',help='Technical research direction, default bullish; other directions are scenarios only')
    p.add_argument('--capital',type=float,help='Optional hypothetical cash capital (INR, no leverage)')
    p.add_argument('--risk-budget',type=float,help='Optional hypothetical maximum gross loss budget per modeled setup (INR, before fees/gaps)')
    p.add_argument('--send',action='store_true')
    p.add_argument('--no-sector-refresh',action='store_true')
    args=p.parse_args(argv)
    if not 1<=args.top<=10 or not 1<=args.budget<=80 or args.min_turnover_cr<0:
        p.error('top 1–10, budget 1–80, turnover nonnegative')
    if not 1<=args.technical_budget<=40 or not math.isfinite(args.min_turnover_cr):p.error('technical-budget 1–40; turnover threshold must be finite')
    if (args.capital is None)!=(args.risk_budget is None):p.error('provide both --capital and --risk-budget, or neither')
    if args.capital is not None and not (math.isfinite(args.capital) and math.isfinite(args.risk_budget) and 0<args.risk_budget<=args.capital):p.error('require 0 < risk budget <= capital, finite INR values')
    now=datetime.now(timezone.utc); state=Path(args.state_dir)
    store=FundamentalStore(state/'fundamentals.sqlite')
    try:
        if args.mode=='import-csv':
            print('Imported',import_csv(args.csv,store),'financial snapshots')
            return 0
        if args.mode=='coverage':
            snapshots=store.snapshots()
            print(f'{len(snapshots)} financial snapshots cached; {len(store.attempts())} distinct companies attempted.')
            if snapshots:print('Sources:',dict(Counter(x.source for x in snapshots.values())))
            return 0
        if args.mode in ('live','technical') and not in_session(now):
            print('Live check runs only 09:15–15:30 IST weekdays. Exchange holidays may return no fresh quotes.')
            return 0
        history,errors=load_history(state/'bhavcopy',now)
        if not history:
            print('No official NSE market report available; no intraday rankings can be issued. '+ '; '.join(errors))
            return 2
        latest,bars=history[0]
        if (now.astimezone(IST).date()-latest).days>5:
            print('Newest completed NSE session is older than five calendar days; refresh failed or extended closure. No rankings.')
            return 2
        print(f'Completed NSE session: {latest}; {len(bars)} ordinary equity rows; {len(history)} verified historical sessions.')
        if errors: print('Market report gaps:', '; '.join(errors))
        companies=CompanyMap(ROOT/'config'/'companies.csv')
        if args.no_sector_refresh:
            files=[state/'ind_nifty500list.csv',state/'ind_niftymicrocap250_list.csv']
        else:files=refresh_all(state)
        for path in files:companies.load(path)
        def sector_of(b):
            return companies.identify(Item('NSE',b.company,'',file_url(b.day),now,b.company,symbol=b.symbol))[2]
        events=news_overlay(state/'news.sqlite',now,companies)
        if args.mode=='quote-check':
            chosen={b.isin:b for b in bars.values() if b.symbol in {x.upper() for x in args.symbol}} if args.symbol else {b.isin:b for b in sorted(bars.values(),key=lambda b:b.turnover_cr,reverse=True)[:5]}
            if not chosen or len(chosen)>100:
                print('Choose 1–100 valid NSE symbols');return 2
            try: rows=Upstox().quotes(list(chosen))
            except APIError as exc:print(str(exc));return 2
            from .quotecheck import previous_close
            from .market_data import number
            print('Quote diagnosis: Upstox V3. Values are samples, not trading signals. NSE reference date:', latest)
            returned=set()
            for row in rows.values():
                if not isinstance(row,dict):continue
                key=str(row.get('instrument_token','')).split('|')[-1]
                b=chosen.get(key)
                if not b:continue
                returned.add(key)
                ltp=number(row.get('last_price'));prev,why=previous_close(row,b.close,ltp) if ltp and ltp>0 else (None,'missing LTP')
                print(f'{b.symbol}: LTP={ltp}, official prior close={b.close}, prev_close_price={row.get("prev_close_price")}, OHLC.close={row.get("ohlc",{}).get("close")}, net_change={row.get("net_change")}, last_trade_time={row.get("last_trade_time")}, validated return={round(100*(ltp/prev-1),3) if prev else "N/A"}, status={why or "reference verified"}')
            print('Requested:',len(chosen),'Returned:',len(returned))
            return 0 if returned else 2
        if args.mode=='sentiment':
            market,sectors=completed_context(bars,sector_of,args.min_turnover_cr)
            for msg in chunk(f'📊 MarketRadar | MARKET & SECTORS\nCompleted session {latest}',context_cards(market,sectors,events),'\n\nObserved breadth, not a prediction. Corporate filings may be incomplete.'):
                print('\n'+msg)
                if args.send:send(msg)
            return 0
        if args.mode=='technical':
            try:
                setups,market,sectors,candidates,inspected,stats,issues,finished=technical_scan(history,sector_of,args.min_turnover_cr,args.technical_budget,args.symbol,args.direction,args.capital,args.risk_budget,events)
            except AuthError as exc:
                print(str(exc));return 2
            label=finished.astimezone(IST).strftime('%d %b %Y %I:%M %p IST')
            title=f'⚡ MarketRadar | LIVE BREAKOUT RESEARCH\n{label}\n📡 Quotes {market.covered}/{market.total}  •  Prefiltered {candidates}\n🕯️ Candles inspected {inspected}  •  Confirmed {len(setups)}  •  Showing {min(args.top,len(setups))}\nMode: {args.direction}; hypothetical levels only'
            blocks=[]
            for idx,s in enumerate(setups[:args.top],1):
                q=s.quote;plan=s.plan
                sect=sector_of(q.bar);sector_context=sectors.get(sect)
                recent=events.get(q.bar.symbol,[])
                filing=max(recent,key=lambda x:(x.priority,x.item.published)) if recent else None
                blocks.append(technical_card(idx,s,sect,sector_context,filing))
            if not setups:blocks.append('Quote data inadequate or suspicious; no validated market signal.' if market.mood.startswith(('Insufficient','Suspect')) else 'No setups passed all current criteria. No signal is a valid outcome; no stale substitutions.')
            if stats:
                print('Exclusions: '+'; '.join(f'{k}: {v}' for k,v in stats.most_common(8)))
                if not setups:
                    diag=Card('🔍 WHY NO SETUPS?')
                    for k,v in stats.most_common(5):diag.text(f'• {k}: {v}')
                    blocks.append(diag.build())
            if issues:
                print('Quote/API diagnostics: '+'; '.join(sorted(set(issues))))
                # Full diagnostic lines remain in the terminal; show actual
                # API errors/coverage warnings to the Telegram recipient.
                errors=[x for x in issues if not x.startswith('Quote audit (V3):')]
                if errors or market.mood.startswith(('Insufficient','Suspect')):
                    blocks.append(Card('⚠️ QUOTE / API STATUS').text('; '.join(sorted(set(errors or issues)))).build())
            for msg in chunk(title,blocks,'\n\nResearch scenarios, not orders, promises or executable entry calls. Costs, slippage, gaps and price changes can invalidate levels; verify live chart and tick size.'):
                print('\n'+msg)
                if args.send:send(msg)
            for msg in chunk(f'📊 MarketRadar | LIVE MARKET & SECTORS\n{label}',context_cards(market,sectors,events),'\n\nObserved sampled breadth and cached filing tags, not forecasts or full-market sentiment.'):
                print('\n'+msg)
                if args.send:send(msg)
            return 0 if market.covered and not market.mood.startswith(('Insufficient','Suspect')) else 2
        if args.mode=='live':
            try: ranked,fresh,target,issues,finished=fetch_live(bars,now,args.min_turnover_cr)
            except AuthError as exc:
                print(str(exc));return 2
            label=finished.astimezone(IST).strftime('%d %b %Y %I:%M %p IST')
            title=f'📈 MarketRadar | LIVE MOMENTUM\n{label}\n📡 Fresh quotes {fresh}/{target}  •  Showing {min(args.top,len(ranked))}\nPrior-session liquidity: {latest}'
            blocks=[]
            for idx,x in enumerate(ranked[:args.top],1):
                blocks.append(live_card(idx,x,sector_of(x.bar)))
            if issues:blocks.append('Partial provider coverage: '+ '; '.join(sorted(set(issues))))
            if not ranked:blocks.append('No fresh quotes met the screen. No guesses or previous-day substitute.')
            for msg in chunk(title,blocks,'\n\nUpstox read-only quotes; timestamps may lag. Research only; no entry signals, orders or forecasts. Partial-day volume is not compared to full-day volume.'):
                print('\n'+msg)
                if args.send:send(msg)
            return 0 if fresh else 2
        # Start with market-wide EOD momentum, and independently overlay recent announcements.
        scanned=momentum(history,args.min_turnover_cr)
        # The prior-session buy-side research list is not a list of the biggest
        # rises AND falls. Extended moves are separate context, never an entry.
        active=[m for m in scanned if .5<=m.move_pct<8 and m.volume_ratio>=1.2]
        extended=[m for m in scanned if m.move_pct>=8][:3]
        active_by_id={x.bar.isin:x for x in active}
        if args.mode=='refresh' or args.refresh:
            candidates={m.bar.isin for m in active[:40]}
            candidates.update(b.isin for b in bars.values() if any(e.sentiment=='Potentially positive' for e in events.get(b.symbol,[])))
            try:
                selected=[b for b in bars.values() if (b.symbol in {x.upper() for x in args.symbol} if args.symbol else b.turnover_cr>=args.min_turnover_cr)]
                if args.symbol and not selected:
                    print('Requested symbols not present in latest NSE ordinary-equity file.')
                    return 2
                print(f'Fundamentals refresh universe: {len(selected)} eligible companies (explicit symbols or liquidity screen).')
                status=refresh_batch(selected,store,sector_of,candidates,args.budget)
                print('Fundamentals refresh:',status)
                if args.mode=='refresh':return 0 if not status.get('failed') or status.get('stored') else 2
            except AuthError as exc:
                print(str(exc))
                if args.mode=='refresh':return 2
        # Explicit normalized CSV import, when provided. Empty default is harmless.
        if Path(args.csv).is_file():
            try:import_csv(args.csv,store)
            except (ValueError,TypeError,KeyError) as exc:
                print('CSV rejected:',str(exc))
                return 2
        # Use validation time AFTER refresh/CSV imports, so fresh snapshots do
        # not look like future-dated data relative to command startup.
        now=datetime.now(timezone.utc)
        snapshots=store.snapshots()
        qualified=[];reasons=Counter()
        for isin,s in snapshots.items():
            if isin not in bars:
                reasons['not in latest ordinary-equity universe']+=1;continue
            b=bars[isin]
            if b.turnover_cr<args.min_turnover_cr:
                reasons['below liquidity threshold']+=1;continue
            fresh=events.get(b.symbol,[])
            positive=any(e.sentiment=='Potentially positive' and e.item.direct_link for e in fresh)
            negative=any(e.sentiment=='Negative' for e in fresh)
            q,reason=rank_quality(s,now,active_by_id[isin].score if isin in active_by_id else 0,positive,negative)
            if q:qualified.append(q)
            else:reasons[reason]+=1
        qualified.sort(key=lambda q:(q.daily,q.quality),reverse=True)
        label=now.astimezone(IST).strftime('%d %b %Y %I:%M %p IST')
        header=f'🌅 MarketRadar | PRIOR-SESSION WATCHLIST (NOT LIVE)\n{label}\nNSE completed session {latest}\n📡 {len(bars)} equity rows  •  {len(history)} sessions\nShowing {min(args.top,len(active))}/{len(active)} positive, non-extended candidates\n{len(scanned)} total unusual-move matches'
        intraday=[]
        for i,m in enumerate(active[:args.top],1):
            b=m.bar
            intraday.append(momentum_card(i,m,sector_of(b)))
        if not intraday:intraday=['No candidates met the liquidity and historical-data requirements.']
        if extended:
            intraday.append('Large prior-session moves (context only; not shortlist entries): '+ '; '.join(f'{m.bar.symbol} {m.move_pct:+.2f}%' for m in extended))
        intraday_footer='Prior-session data, not live entry/exit signals. Verify corporate actions, liquidity and live chart.'
        fheader=f'💎 MarketRadar | FUNDAMENTAL RESEARCH (SWING / DELIVERY)\n{label}\nCached fundamentals: {sum(i in bars and bars[i].turnover_cr>=args.min_turnover_cr for i in snapshots)}/{sum(b.turnover_cr>=args.min_turnover_cr for b in bars.values())} liquid equities | Eligible {len(qualified)} | Showing {min(args.top,len(qualified))}'
        fblocks=[]
        trends={}
        if args.swing_technical and qualified:
            try:
                trends,trend_errors=swing_context([bars[q.item.isin] for q in qualified[:args.top]])
                if trend_errors:print('Daily chart coverage:', '; '.join(trend_errors))
            except AuthError as exc:print('Daily chart coverage:',str(exc))
        for i,q in enumerate(qualified[:args.top],1):
            s=q.item;b=bars[s.isin]
            fresh=events.get(b.symbol,[])
            filing=max(fresh,key=lambda e:(e.priority,e.item.published)) if fresh else None
            fblocks.append(fundamental_card(i,q,b,latest,trends.get(b.isin),args.swing_technical,filing))
        if not fblocks:fblocks=['No stocks currently pass the evidence/quality gates. Refresh authorized fundamentals or import verified CSV; never fill the list with guesses.']
        missing=sum(b.turnover_cr>=args.min_turnover_cr and i not in snapshots for i,b in bars.items())
        if missing: fblocks.append(f'Coverage: {missing} eligible liquid NSE equities lack a stored fundamental snapshot. No market-wide quality claim.')
        if reasons:
            print('Excluded cached candidates: '+ '; '.join(f'{k}: {v}' for k,v in reasons.most_common(5)))
            if not qualified:
                fblocks.append(Card('🔍 EVIDENCE GAPS').text('; '.join(f'{k}: {v}' for k,v in reasons.most_common(5))).build())
        ffooter='\n\nHeuristic research list, not buy/sell calls or calibrated return estimates. No full governance review or live technical confirmation.'
        mk,sect=completed_context(bars,sector_of,args.min_turnover_cr)
        sentiment=list(chunk(f'📊 MarketRadar | MARKET & SECTORS\nCompleted session {latest}',context_cards(mk,sect,events),'\n\nObserved breadth, not a forecast.'))
        for msg in [*chunk(header,intraday,intraday_footer,extra_actions=(Action('📂 Official NSE daily file',file_url(latest)),)),*chunk(fheader,fblocks,ffooter),*sentiment]:
            print('\n'+msg)
            if args.send:send(msg)
        return 0
    finally:store.close()

if __name__=='__main__':
    raise SystemExit(main())
