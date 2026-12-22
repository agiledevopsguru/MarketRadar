import unittest
import tempfile
from dataclasses import replace
from pathlib import Path
from datetime import datetime,timezone,timedelta
from marketradar.feeds import Item,parse_detailed
from marketradar.classify import CompanyMap,classify
from marketradar.intelligence import order_value,attention
from marketradar.store import Store,same_notice,decode
from marketradar.telegram import messages

ROOT=Path(__file__).resolve().parents[1]
NOW=datetime(2026,12,22,7,tzinfo=timezone.utc)

class V2Tests(unittest.TestCase):
    def setUp(self):
        self.companies=CompanyMap(ROOT/"config/companies.csv")
    def event(self,desc,url="https://example.com/1.pdf",source="NSE",direct=True):
        return classify(Item(source,"Talbros Automotive Components Ltd",desc,url,NOW,
                             "Talbros Automotive Components Ltd",direct_link=direct),self.companies)
    def test_linkless_screening_and_stats(self):
        raw=b"""<rss><channel>
        <item><title>Talbros Automotive Components Ltd</title><link/><description>Secures new orders worth Rs 100 crore</description><pubDate>22-Dec-2026 12:30:00</pubDate></item>
        <item><title>Fund</title><description>Net asset value</description><pubDate>22-Dec-2026 12:30:00</pubDate></item>
        <item><title>Broken</title><link>https://example.com/x</link><pubDate>bad</pubDate></item>
        </channel></rss>"""
        rows,stats=parse_detailed(raw,{"name":"NSE","kind":"exchange","announcement_page":"https://example.com/index"})
        self.assertEqual((stats.total,stats.direct,stats.fallback,stats.rejected),(3,0,2,1))
        event=classify(rows[0],self.companies)
        self.assertFalse(event.item.direct_link)
        self.assertIsNone(classify(rows[1],self.companies))
        self.assertIn("no direct attachment",next(messages([event],["NSE OK"],NOW,"digest",1))[0])
    def test_fallback_event_identity(self):
        a=self.event("Received purchase order worth Rs 100 crore",url="https://example.com/index",direct=False)
        b=self.event("Received purchase order worth Rs 101 crore",url="https://example.com/index",direct=False)
        self.assertNotEqual(a.key,b.key)
    def test_amount_context(self):
        self.assertEqual(order_value("New orders worth ₹1,000 crore; export segment ₹700 crore.")[1],1000)
        self.assertEqual(order_value("Received a purchase order for INR 100 lakh.")[1],1)
        self.assertEqual(order_value("Revenue Rs 950 crore; operating profit Rs 50 crore."),("",None))
        self.assertEqual(order_value("Contract value of 194.49 crore")[1],194.49)
        self.assertEqual(order_value("orders worth 100 crore and contracts worth 200 crore"),("",None))
        self.assertEqual(order_value("orders worth USD 100 million"),("",None))
    def test_watchlist_and_priority(self):
        e=self.event("Secures new orders worth ₹100 crore")
        a,_=attention(e,NOW,())
        b,reasons=attention(e,NOW,{"TALBROAUTO"})
        self.assertGreater(b,a)
        self.assertIn("your watchlist",reasons)
        self.assertLessEqual(b,100)
        self.assertGreater(a,attention(e,NOW+timedelta(days=2),())[0])
    def test_expected_order_not_win(self):
        self.assertIsNone(self.event("Invited bids for supply orders"))
        self.assertIsNone(self.event("No new orders have been awarded"))
    def test_conflicting_amount_not_duplicate(self):
        a=self.event("Secured new purchase order worth Rs 100 crore from test customer")
        b=self.event("Secured new purchase order worth Rs 101 crore from test customer",url="https://example.com/2.pdf",source="BSE")
        self.assertFalse(same_notice(a,b))
    def test_cross_exchange_alias_and_state(self):
        a=self.event("Received purchase order for Rs 200 crore from example customer")
        b=self.event("Talbros Automotive Components Limited has informed the Exchange regarding received purchase order for Rs 200 crore from example customer",url="https://example.com/2.pdf",source="BSE")
        with tempfile.TemporaryDirectory() as d:
            store=Store(Path(d)/"events.sqlite")
            try:
                self.assertTrue(store.add(a))
                self.assertFalse(store.add(b))
                self.assertTrue(store.known(b.key))
                result=store.pending(NOW-timedelta(days=1),NOW)
                self.assertEqual(len(result),1)
                self.assertEqual(result[0].alternate_links[0][0],"BSE")
                store.mark_sent([a.key])
                self.assertEqual(store.summary()["sent"],1)
                store.record_run(NOW,[{"source":"NSE","ok":True}],{"new":1})
                self.assertEqual(store.summary()["recent_runs"][0]["totals"]["new"],1)
            finally:
                store.close()
if __name__=="__main__":
    unittest.main()
