import unittest
import tempfile
from pathlib import Path
from datetime import datetime, timedelta, timezone
from dataclasses import replace
from unittest.mock import patch
from marketradar.feeds import Item, parse, publication_date, IST
from marketradar.classify import CompanyMap, classify, amounts
from marketradar.store import Store
from marketradar.telegram import messages, api, send

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 22, 7, tzinfo=timezone.utc)
SRC = {"name": "BSE", "kind": "exchange", "url": "https://example.com/feed"}

def item(desc, title="Talbros Automotive Components Ltd", url="https://example.com/1.pdf", **kwargs):
    return Item("BSE", title, desc, url, NOW, title, **kwargs)

class FeedTests(unittest.TestCase):
    def test_bse_style_ist(self):
        raw = b"""<rss version="2.0"><channel>
        <item><title>Talbros Automotive Components Ltd (123456)</title><link>https://example.com/a.pdf</link>
        <description>Receipt of &lt;b&gt;Purchase Order&lt;/b&gt; of Rs. 100 crore</description>
        <pubDate>22-Dec-2026 12:30:00</pubDate><scripcode>123456</scripcode></item>
        <item><title>Broken</title><link/><description>no link</description><pubDate>22-Dec-2026 12:30:00</pubDate></item>
        </channel></rss>"""
        rows, skipped = parse(raw, SRC)
        self.assertEqual(skipped, 1)
        self.assertEqual(rows[0].published, NOW)
        self.assertEqual(rows[0].company, "Talbros Automotive Components Ltd")
        self.assertEqual(rows[0].description, "Receipt of Purchase Order of Rs. 100 crore")
        self.assertEqual(rows[0].code, "123456")

    def test_timezones(self):
        self.assertEqual(publication_date("Tue, 22 Dec 2026 12:30:00 +0530"), NOW)
        self.assertEqual(publication_date("2026-12-22T07:00:00Z"), NOW)
        self.assertIsNone(publication_date("bad date"))
        self.assertIsNone(publication_date("22-Dec-2026 12:30:00", False))

    def test_atom(self):
        raw = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry>
        <title>Talbros wins order</title><link rel="alternate" href="https://example.com/1"/>
        <summary>Order valued at Rs 50 crore</summary><published>2026-12-22T07:00:00Z</published>
        </entry></feed>"""
        rows, skipped = parse(raw, {"name":"TEST","kind":"news"})
        self.assertEqual(skipped, 0)
        self.assertEqual(rows[0].url, "https://example.com/1")

    def test_reject_html_and_entities(self):
        for raw in (b"<html/>",b"<!DOCTYPE rss [<!ENTITY a 'x'>]><rss/>"):
            with self.assertRaises(ValueError):
                parse(raw, SRC)

class ClassifierTests(unittest.TestCase):
    def setUp(self):
        self.mapping = CompanyMap(ROOT / "config" / "companies.csv")

    def test_talbros(self):
        e = classify(item("Secures new orders worth Rs 1,000 crore, including Rs 700 crore export orders and Rs 100 crore EV orders"), self.mapping)
        self.assertEqual(e.symbol, "TALBROAUTO")
        self.assertEqual(e.sector, "Auto & Auto Components")
        self.assertEqual(e.category, "Order / contract win")
        self.assertEqual(len(e.amount_mentions), 3)

    def test_plain_secures(self):
        self.assertEqual(classify(item("Secures new orders"),self.mapping).priority, 3)

    def test_routine_and_ambiguous_order(self):
        for desc in ("Trading window closure", "Newspaper advertisement", "Order received", "Intimation of receipt of order"):
            self.assertIsNone(classify(item(desc),self.mapping))

    def test_legal_not_positive(self):
        e = classify(item("Order passed by the Office of the Appellate Authority, State Tax"),self.mapping)
        self.assertEqual(e.category, "Regulatory / legal development")
        self.assertEqual(e.sentiment, "Review")

    def test_cancellation(self):
        e = classify(item("Purchase order cancelled by customer"),self.mapping)
        self.assertEqual(e.sentiment,"Negative")

    def test_unknown_company_retained(self):
        e = classify(item("Received purchase order of Rs 2 crore",title="Unknown SME"),self.mapping)
        self.assertEqual(e.sector, "Sector unclassified")
        self.assertEqual(e.company, "Unknown SME")

    def test_debt_mutual_fund_excluded(self):
        self.assertIsNone(classify(item("Received new purchase order",code="977222"),self.mapping))
        self.assertIsNone(classify(item("Received order",title="Test Mutual Fund ETF"),self.mapping))
        self.assertIsNone(classify(item("Secured contract",url="https://example.com/content/debt/WDM/file.pdf"),self.mapping))

    def test_amounts_are_not_added(self):
        self.assertEqual(amounts("₹1,000 crore, Rs. 100 crore, 25 lakh"),("₹1,000 crore","Rs. 100 crore","25 lakh"))

class StorageAndDeliveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name)/"test.sqlite")
        self.mapping = CompanyMap(ROOT / "config" / "companies.csv")
        self.event = classify(item("Received a purchase order for Rs 100 crore"),self.mapping)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_dedup_and_delivery_state(self):
        self.assertTrue(self.store.add(self.event))
        self.assertFalse(self.store.add(self.event))
        cross = replace(self.event, key="another-exchange", item=replace(self.event.item, url="https://example.com/2"))
        self.assertFalse(self.store.add(cross))
        separate = classify(item("Received a purchase order for Rs 105 crore", url="https://example.com/3"), self.mapping)
        self.assertTrue(self.store.add(separate))
        self.assertEqual(len(self.store.pending(NOW-timedelta(days=1),NOW)),2)
        self.store.mark_sent([self.event.key])
        self.assertEqual([x.key for x in self.store.pending(NOW-timedelta(days=1),NOW)],[separate.key])

    def test_persistence(self):
        self.store.add(self.event)
        self.store.mark_sent([self.event.key])
        self.store.close()
        self.store = Store(Path(self.tmp.name)/"test.sqlite")
        self.assertEqual(self.store.pending(NOW-timedelta(days=1),NOW),[])

    def test_message_split_and_status(self):
        events = [replace(self.event,key=str(i), company=f"Test company {i}") for i in range(35)]
        chunks = list(messages(events,["BSE OK","NSE UNAVAILABLE"],NOW,"digest",35))
        self.assertGreater(len(chunks), 1)
        self.assertIn("NSE UNAVAILABLE",chunks[0][0])
        self.assertEqual(sum(len(keys) for _,keys in chunks),35)
        for text, keys in chunks:
            self.assertLessEqual(len(text.encode("utf-16-le"))//2,3400)

    def test_secret_error(self):
        with self.assertRaisesRegex(RuntimeError, "Invalid bot token"):
            api("secret!","getUpdates",{})
        with patch("marketradar.telegram.urllib.request.urlopen",side_effect=OSError("token should not leak")):
            with self.assertRaisesRegex(RuntimeError,"connection failed"):
                api("123:abc","getUpdates",{})

if __name__ == "__main__":
    unittest.main()
