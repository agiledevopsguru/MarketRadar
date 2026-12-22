import unittest
from datetime import datetime,date,timezone,timedelta
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from marketradar.fundamental_data import Fundamentals,from_upstox,FundamentalStore
from marketradar.market_data import Bar
from marketradar.scanner import momentum
from marketradar.live import rank_live
from marketradar.quality import rank_quality
from marketradar.upstox import Upstox,AuthError,APIError

NOW=datetime(2026,12,22,7,tzinfo=timezone.utc)

def statement(categories,period='yearly'):
    return {'type':'consolidated','units_in':'crore','time_period':period,'income_statement':[{'category':k,'history':[{'period':p,'value':v} for p,v in h]} for k,h in categories.items()]}

def sample():
    annual=statement({'revenue':[('Mar 2026',120),('Mar 2025',100)],'net_profit':[('Mar 2026',15),('Mar 2025',10)]})
    q=statement({'revenue':[('Sep 2026',32),('Sep 2025',25)],'net_profit':[('Sep 2026',5),('Sep 2025',3)]},'quarterly')
    cash={'type':'consolidated','units_in':'crore','cash_flow':[{'category':'operating','history':[{'period':'Mar 2026','value':17}]}]}
    bs={'type':'consolidated','units_in':'crore','history':[{'period':'Mar 2026','total_asset':100,'total_liability':40}],'full_statement':None}
    ratios=[{'name':'ROE','company_value':'20%'},{'name':'ROCE','company_value':'22%'},{'name':'P/E','company_value':'15','sector_value':'20'}]
    return from_upstox('INE000A01001','DEMO','Example Co','Capital Goods',annual,q,cash,bs,ratios,NOW)

class DailyTests(unittest.TestCase):
    def test_units_period_cash_and_debt(self):
        s=sample()
        self.assertEqual(s.revenue,120)
        self.assertEqual(s.ocf,17)
        self.assertEqual(s.liabilities_assets_pct,40)
        self.assertIsNone(s.debt_equity)
        self.assertAlmostEqual(s.quarter_profit_yoy,66.66666666666667)
    def test_quality_with_complete_data(self):
        s=sample()
        q,reason=rank_quality(s,NOW,75,True)
        self.assertIsNone(reason)
        self.assertGreaterEqual(q.quality,60)
        self.assertEqual(q.kind,'Swing/delivery research')
        self.assertTrue(any('debt/equity' in x for x in q.risks))
    def test_missing_not_invented(self):
        for s in (replace(sample(),ocf=None),replace(sample(),pe=None),replace(sample(),model='unknown'),replace(sample(),model='financial')):
            q,reason=rank_quality(s,NOW)
            self.assertIsNone(q)
            self.assertTrue(reason)
    def test_stale_and_negative(self):
        s=sample()
        self.assertIsNone(rank_quality(s,NOW+timedelta(days=16))[0])
        self.assertIsNone(rank_quality(s,NOW,negative=True)[0])
    def test_rotation_cache(self):
        with TemporaryDirectory() as d:
            st=FundamentalStore(Path(d)/'fund.sqlite')
            st.put(sample())
            self.assertEqual(st.snapshots()['INE000A01001'].profit,15)
            st.attempt('INE000A01001',NOW,'ok')
            self.assertEqual(st.attempts()['INE000A01001'],NOW)
            st.close()
    def test_baseline_and_value(self):
        d=NOW.date()
        b=Bar(d,'INE000A01001','DEMO','Demo',100,120,99,115,100,1000,40)
        hist=[(d,{b.isin:b})]+[(d-timedelta(days=i),{b.isin:replace(b,day=d-timedelta(days=i),volume=100)}) for i in range(1,6)]
        result=momentum(hist)
        self.assertAlmostEqual(result[0].move_pct,15)
        self.assertEqual(result[0].volume_ratio,10)
        self.assertEqual(momentum(hist[:2]),[])
        self.assertEqual(momentum(hist,min_turnover=100),[])
    def test_live_freshness_and_corporate_action(self):
        b=Bar(NOW.date()-timedelta(days=1),'INE000A01001','DEMO','Demo',100,110,90,100,100,1000,40)
        row={'instrument_token':'NSE_EQ|'+b.isin,'last_trade_time':int(NOW.timestamp()*1000),'last_price':105,'prev_close_price':100,'ohlc':{'close':100,'high':106,'low':99},'volume':2000000,'average_price':103}
        results,n=rank_live({'demo':row},{b.isin:b},NOW)
        self.assertEqual(n,1)
        self.assertGreater(results[0].score,0)
        self.assertAlmostEqual(results[0].move,5)
        self.assertEqual(rank_live({'demo':row},{b.isin:b},NOW+timedelta(minutes=16)),([],0))
        row['prev_close_price']=50
        self.assertEqual(rank_live({'demo':row},{b.isin:b},NOW),([],0))
    def test_get_only_allowlist(self):
        a=Upstox('test-token')
        with self.assertRaises(APIError):
            a.get('INE000A01001','orders')
        with self.assertRaises(APIError):
            a.get('bad','key-ratios')

if __name__=='__main__':unittest.main()
