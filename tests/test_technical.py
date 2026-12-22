import unittest
from datetime import datetime,date,timedelta,timezone
from dataclasses import replace
from unittest.mock import patch
from marketradar.feeds import IST
from marketradar.market_data import Bar
from marketradar.technical import (Candle,Quote,parse_candles,ema,rsi,atr,vwap,swing_trend,
    breadth,market_context,parse_quotes,assess,model_levels,session_contiguous)
from marketradar.upstox import Upstox,APIError
from marketradar.context import completed_context,context_blocks

DAY=date(2026,12,22)
NOW=datetime(2026,12,22,9,46,tzinfo=IST)
ID='INE000A01001'
PRIOR=[date(2026,12,d) for d in (21,18,17,16,15)]

def row(day,i,o,h,l,c,v=1000):
    return [(datetime(day.year,day.month,day.day,9,15,tzinfo=IST)+timedelta(minutes=5*i)).isoformat(),o,h,l,c,v,0]

def fixture():
    history=[]
    past=[]
    for d in PRIOR:
        history.append((d,{ID:Bar(d,ID,'DEMO','Demo',100,101,99,100,100,1000000,50)}))
        for i in range(75):
            c=100+(.15 if i%2 else -.15)
            if i==74:c=100
            past.append(row(d,i,100,max(100,c)+.1,min(100,c)-.1,c))
    current=[row(DAY,0,100,100.3,99.8,100.1),
        row(DAY,1,100.1,100.4,99.9,100.25),
        row(DAY,2,100.25,100.5,100,100.2),
        row(DAY,3,100.2,100.45,100,100.15),
        row(DAY,4,100.15,100.48,100.1,100.35),
        row(DAY,5,100.35,100.85,100.2,100.65,2000)]
    q=Quote(history[0][1][ID],100.64,.64,20,NOW,.04,120,80,100.85,99.8)
    return q,current,past,history

class TechnicalTests(unittest.TestCase):
    def test_indicators(self):
        self.assertEqual(ema([10]*21,21),10)
        self.assertEqual(rsi([10]*20),50)
        self.assertEqual(rsi(list(range(1,20))),100)
        self.assertEqual(rsi(list(range(20,0,-1))),0)
        self.assertIsNone(rsi([1,2]))
        bars=parse_candles([row(DAY,i,10,11,9,10,100) for i in range(20)],NOW+timedelta(hours=2),[DAY])
        self.assertAlmostEqual(atr(bars),2)
        self.assertAlmostEqual(vwap(bars),10)
    def test_partial_duplicate_and_wrong_date(self):
        rows=[row(DAY,0,100,101,99,100),row(DAY,6,100,101,99,100),row(PRIOR[0],1,100,101,99,100)]
        self.assertEqual(len(parse_candles(rows,NOW,[DAY])),1)
        rows.append(row(DAY,0,100,102,99,101))
        self.assertEqual(parse_candles(rows,NOW,[DAY]),[])
    def test_positive_breakout_and_volume(self):
        q,t,p,h=fixture()
        s,why=assess(q,t,p,h,NOW,capital=10000,risk_budget=50)
        self.assertIsNone(why,why)
        self.assertEqual(s.direction,'Bullish')
        self.assertAlmostEqual(s.relative_volume,2)
        self.assertEqual(s.baseline_count,5)
        self.assertLessEqual(s.plan.quantity*s.plan.risk_per_share,50)
        self.assertLessEqual(s.plan.quantity*s.plan.entry,10000)
        self.assertGreaterEqual(s.plan.target2-s.plan.entry,2*s.plan.risk_per_share-1e-7)
    def test_insufficient_and_stale(self):
        q,t,p,h=fixture()
        self.assertIsNone(assess(q,t[:-1],p,h,NOW)[0])
        self.assertIsNone(assess(q,t,p,h,NOW+timedelta(minutes=5))[0])
        self.assertIsNone(assess(q,t,p[:150],h,NOW)[0])
        t[-1][5]=1000
        self.assertIsNone(assess(q,t,p,h,NOW)[0])
    def test_invalid_trade_conditions(self):
        q,t,p,h=fixture()
        for changed in (replace(q,stamp=NOW-timedelta(minutes=2)),replace(q,spread=None),replace(q,spread=.5),replace(q,price=101.5),replace(q,upper=100.8),replace(q,move=9)):
            self.assertIsNone(assess(changed,t,p,h,NOW)[0])
    def test_risk_model(self):
        c=Candle(NOW,100,101,99.7,100.5,1000)
        bull=model_levels('Bullish',100,c,.8,100.5,10000,50)
        self.assertIsNotNone(bull)
        self.assertLess(bull.stop,bull.entry)
        self.assertGreaterEqual(bull.target2-bull.entry,2*bull.risk_per_share-1e-7)
        self.assertIsNone(model_levels('Bullish',100,c,.8,102))
        self.assertIsNone(model_levels('Bullish',100,c,.8,99.9))
        bear=model_levels('Bearish',101,c,.8,100.6,10000,50)
        self.assertIsNotNone(bear)
        self.assertGreater(bear.stop,bear.entry)
        self.assertGreaterEqual(bear.entry-bear.target2,2*bear.risk_per_share-1e-7)
    def test_breadth_coverage_not_winners_only(self):
        q,*_=fixture()
        quotes=[replace(q,move=m) for m in (1,2,-1,-2,0)]
        b=breadth(quotes,5)
        self.assertEqual((b.up,b.down,b.flat),(2,2,1))
        self.assertEqual(b.mood,'Mixed')
        self.assertEqual(breadth(quotes,20).mood,'Insufficient coverage')
    def test_quote_timestamp_and_previous_close(self):
        q,*_=fixture()
        data={'instrument_token':'NSE_EQ|'+ID,'last_trade_time':str(int(NOW.timestamp()*1000)),'last_price':101,'prev_close_price':100,'ohlc':{'close':100,'high':102,'low':99},'volume':1000000,'average_price':100,'depth':{'buy':[{'price':100.98,'quantity':50}],'sell':[{'price':101.02,'quantity':50}]},'upper_circuit_limit':120,'lower_circuit_limit':80}
        self.assertIn(ID,parse_quotes({'demo':data},{ID:q.bar},NOW))
        self.assertEqual(parse_quotes({'demo':data},{ID:q.bar},NOW+timedelta(minutes=4)),{})
        data['prev_close_price']=80
        self.assertEqual(parse_quotes({'demo':data},{ID:q.bar},NOW),{})
    def test_api_paths_get_only(self):
        api=Upstox('unit-test')
        with patch.object(api,'_request',return_value={'candles':[]}) as req:
            api.candles(ID)
            self.assertEqual(req.call_args.args[0],'/v3/historical-candle/intraday/NSE_EQ%7C'+ID+'/minutes/5')
            api.candles(ID,start=PRIOR[-1],end=PRIOR[0])
            self.assertTrue(req.call_args.args[0].endswith('/minutes/5/2026-12-21/2026-12-15'))
            with self.assertRaises(APIError):api.candles('bad')
    def test_swing_trend_completed_only(self):
        q,*_=fixture()
        b=q.bar
        days=[b.day-timedelta(days=i) for i in range(90) if (b.day-timedelta(days=i)).weekday()<5]
        rows=[row(d,0,100,101,99,100) for d in days]
        rows.append(row(DAY,0,500,501,499,500))
        t=swing_trend(rows,b)
        self.assertEqual(t.day,b.day)
        self.assertEqual(t.ema50,100)
        self.assertEqual(t.rsi,50)
        self.assertIsNone(swing_trend(rows[:20],b))
        self.assertIsNone(swing_trend(rows,replace(b,close=110)))
    def test_completed_context_and_news_missing(self):
        q,*_=fixture()
        m,s=completed_context({ID:q.bar},lambda b:'Auto')
        self.assertEqual(m.total,1)
        self.assertEqual(s['Auto'].covered,1)
        self.assertIn('unknown',context_blocks(m,s,{})[-1])

if __name__=='__main__':unittest.main()
