import unittest
from datetime import datetime,timedelta,timezone
from pathlib import Path
from dataclasses import replace
from collections import Counter
from tempfile import TemporaryDirectory
from unittest.mock import patch
from marketradar.feeds import Item,IST
from marketradar.classify import classify,CompanyMap
from marketradar.quotecheck import previous_close,suspect_flat
from marketradar.technical import parse_quotes
from marketradar.market_data import Bar
from marketradar.upstox import Upstox
from marketradar.quality import rank_quality
from marketradar.store import Store
from test_daily import sample

NOW=datetime(2026,12,22,14,22,tzinfo=IST)
ISIN='INE000A01001'
ROOT=Path(__file__).resolve().parents[1]

class V41Tests(unittest.TestCase):
    def setUp(self):
        self.map=CompanyMap(ROOT/'config/companies.csv')
    def item(self,description,source='NSE',suffix='a',published=NOW):
        return Item(source,'Neueon Corporation Limited',description,'https://example.com/'+suffix,published,'Neueon Corporation Limited')
    def test_routine_filings_suppressed(self):
        for text in [
          'The Federal Bank Limited has informed the Exchange regarding Allotment of Securities |SUBJECT: Alteration Of Capital and Fund Raising-XBRL',
          'The Exchange has received the disclosure under Regulation 29(1) of SEBI (Substantial Acquisition of Shares & Takeovers) Regulations, 2011 for a shareholder',
          'The Exchange has received the updates on revised disclosure under Regulation 10(6) of SEBI',
          'Integrated Filing- Financials|Revision|Correct EPS',
          "Company received observation letter with No adverse observation and No objection"]:
            self.assertIsNone(classify(self.item(text),self.map),text)
        for text in ['Company received purchase order worth Rs 100 crore |SUBJECT: Bagging/Receiving of orders/contracts',
                     'Company has agreed to acquisition of a subsidiary','Company received tax demand notice']:
            self.assertIsNotNone(classify(self.item(text),self.map),text)
    def test_cross_exchange_partnership_duplicate(self):
        a=classify(self.item('Strategic partnership with EDAC Engineering Limited. |SUBJECT: Agreements'),self.map)
        b=classify(self.item('Strategic partnership with EDAC Engineering Limited as per enclosed letter','BSE','b',NOW+timedelta(minutes=13)),self.map)
        with TemporaryDirectory() as d:
            st=Store(Path(d)/'db')
            self.assertTrue(st.add(a))
            self.assertFalse(st.add(b))
            st.close()
    def test_coc_pdf_xml_companion(self):
        a=classify(self.item('Corporate Insolvency Resolution Process for meetings of Committee of Creditors',suffix='a.xml'),self.map)
        b=classify(self.item('Corporate Insolvency Resolution Process Notice of 10th Meeting of Committee of Creditors',suffix='b.pdf',published=NOW+timedelta(minutes=1)),self.map)
        with TemporaryDirectory() as d:
            st=Store(Path(d)/'db')
            self.assertTrue(st.add(a))
            self.assertFalse(st.add(b))
            st.close()
    def test_explicit_close_not_current_ohlc(self):
        b=Bar(NOW.date()-timedelta(days=1),ISIN,'DEMO','Example',100,103,99,100,98,1000000,30)
        row={'instrument_token':'NSE_EQ|'+ISIN,'last_trade_time':int(NOW.timestamp()*1000),
             'last_price':105,'prev_close_price':100,'net_change':5,'ohlc':{'close':105,'high':106,'low':99},
             'volume':2000000,'average_price':103}
        q=parse_quotes({'demo':row},{ISIN:b},NOW)
        self.assertAlmostEqual(q[ISIN].move,5)
        del row['prev_close_price']
        self.assertAlmostEqual(parse_quotes({'demo':row},{ISIN:b},NOW)[ISIN].move,5)
        del row['net_change']
        audit=Counter()
        self.assertEqual(parse_quotes({'demo':row},{ISIN:b},NOW,audit),{})
        self.assertEqual(audit['missing prev_close_price/net_change'],1)
    def test_close_mismatch_and_flat_guard(self):
        self.assertIsNone(previous_close({'prev_close_price':50},100,51)[0])
        self.assertTrue(suspect_flat([0.]*214))
        self.assertFalse(suspect_flat([0]*10+[1]*20+[-1]*20))
    def test_v3_quote_path(self):
        api=Upstox('unit-test')
        with patch.object(api,'_request',return_value={}) as req:
            api.quotes([ISIN])
            self.assertTrue(req.call_args.args[0].startswith('/v3/market-quote/quotes?'))
    def test_report_accepts_just_refreshed_snapshot(self):
        from marketradar.daily import main
        from marketradar.fundamental_data import FundamentalStore
        from contextlib import redirect_stdout
        import io
        real_now=datetime.now(timezone.utc)
        b=Bar(real_now.astimezone(IST).date()-timedelta(days=1),ISIN,'DEMO','Demo',100,103,99,100,98,1000000,30)
        # Return a snapshot created AFTER report started; no real API calls.
        def refresh(selected,store,sector_of,candidates,budget):
            import time
            time.sleep(.02)
            snap=replace(sample(),isin=ISIN,annual_period=(real_now.date()-timedelta(days=120)).isoformat(),fetched_at=datetime.now(timezone.utc).isoformat())
            store.put(snap)
            return {'stored':1}
        with TemporaryDirectory() as d,patch('marketradar.daily.load_history',return_value=([(b.day,{ISIN:b})],[])),patch('marketradar.daily.refresh_batch',side_effect=refresh):
            out=io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(main(['report','--refresh','--state-dir',d,'--no-sector-refresh']),0)
            self.assertIn('Eligible 1 | Showing 1',out.getvalue())
    def test_weak_fundamentals_rejected(self):
        q,why=rank_quality(replace(sample(),roe=7.6,roce=10.7,pe=50.1,sector_pe=28.2),NOW)
        self.assertIsNone(q)
        self.assertIn('ROE',why)
        self.assertIsNotNone(rank_quality(sample(),NOW)[0])

if __name__=='__main__':unittest.main()
