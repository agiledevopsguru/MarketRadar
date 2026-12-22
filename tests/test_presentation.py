import unittest
from datetime import datetime
from html.parser import HTMLParser
from unittest.mock import patch
from marketradar.feeds import IST
from marketradar.presentation import Card,Action,pages,units,chart_url,safe_url
from marketradar.telegram import send,messages
from marketradar.ui_preview import examples
from marketradar.feeds import Item
from marketradar.classify import classify,CompanyMap
from pathlib import Path
from dataclasses import replace

NOW=datetime(2026,12,22,14,40,tzinfo=IST)
class TelegramTags(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack=[];self.visible=[]
    def handle_starttag(self,tag,attrs):
        assert tag in {'b','i','pre','a'},tag
        if tag=='a':assert safe_url(dict(attrs)['href'])
        self.stack.append(tag)
    def handle_endtag(self,tag):
        assert self.stack.pop()==tag
    def handle_data(self,data):self.visible.append(data)

class PresentationTests(unittest.TestCase):
    def test_safe_rich_html_and_payload(self):
        c=Card('A & B <company>','Sector <unknown>').field('Amount','₹1,000 & <script>')
        c.action('Filing','https://www.nseindia.com/filing?a=1&b=2')
        c.action('Bad','javascript:alert(1)')
        msg,keys=next(pages('🧪 Test',[c.build()],'Research only'))
        self.assertIn('&lt;script&gt;',msg.html)
        self.assertIn('&amp;',msg.html)
        self.assertEqual(len(msg.keyboard[0]),1)
        with patch('marketradar.telegram.credentials',return_value=('fake-token','123')),patch('marketradar.telegram.api') as api,patch('marketradar.telegram.time.sleep'):
            send(msg)
            token,method,payload=api.call_args.args
            self.assertEqual(method,'sendMessage')
            self.assertEqual(payload['parse_mode'],'HTML')
            self.assertEqual(payload['text'],msg.html)
            self.assertEqual(payload['reply_markup']['inline_keyboard'][0][0]['url'],'https://www.nseindia.com/filing?a=1&b=2')
            self.assertTrue(payload['link_preview_options']['is_disabled'])
    def test_pagination_and_delivery_ids(self):
        cards=[Card(f'Company {i}',group='Auto' if i<9 else 'IT',key=str(i)).text('🔎 '+('abc '*75)).action('Filing','https://www.nseindia.com/filing').build() for i in range(16)]
        result=list(pages('Test',[*cards],'Research',limit=1000,max_cards=3))
        self.assertGreater(len(result),1)
        self.assertEqual([k for _,keys in result for k in keys],list(map(str,range(16))))
        for i,(msg,keys) in enumerate(result,1):
            self.assertLessEqual(units(msg),1000)
            self.assertLessEqual(units(msg.visible),1000)
            self.assertIn(f'📄 {i}/{len(result)}',msg)
            self.assertEqual(len(msg.keyboard),len(keys))
            self.assertIn('📂',msg)
    def test_whole_demo_html_valid_and_mobile_length(self):
        demos=list(examples(NOW))
        self.assertEqual(len(demos),6)
        for m in demos:
            self.assertIn('SYNTHETIC DATA',m)
            parser=TelegramTags()
            parser.feed(m.html);parser.close()
            self.assertEqual(parser.stack,[])
            self.assertLessEqual(units(''.join(parser.visible)),3200)
        self.assertIn('<pre>',demos[1].html)
        self.assertIn('Invalidation',demos[1].html)
        self.assertIn('chart',demos[1].keyboard[0][0]['text'])
        self.assertIn('SECTOR BREADTH',demos[-1].html)
    def test_links_no_unsafe_or_unknown_symbol(self):
        self.assertIsNone(safe_url('https://user:pass@example.com/file'))
        self.assertIsNone(safe_url('http://example.com'))
        self.assertIsNone(safe_url('https://example.com/\n'))
        self.assertIsNone(chart_url('Unclassified company'))
        self.assertEqual(chart_url('RELIANCE'),'https://in.tradingview.com/symbols/NSE-RELIANCE/')
    def test_news_sector_page_buttons(self):
        mapping=CompanyMap(Path(__file__).resolve().parents[1]/'config'/'companies.csv')
        item=Item('BSE','Talbros Automotive Components Ltd','Secures new orders worth Rs 100 crore','https://www.bseindia.com/example.pdf',NOW,'Talbros Automotive Components Ltd')
        e=classify(item,mapping)
        msg,keys=next(messages([e],['BSE OK'],NOW,'digest',1))
        self.assertIn('AUTO &amp; AUTO COMPONENTS',msg.html)
        self.assertEqual(keys,[e.key])
        self.assertEqual(len(msg.keyboard[0]),2)
        self.assertEqual(msg.keyboard[0][0]['url'],item.url)
        self.assertIn('TALBROAUTO',msg.keyboard[0][1]['url'])
    def test_plain_connection_test_still_works(self):
        with patch('marketradar.telegram.credentials',return_value=('fake','123')),patch('marketradar.telegram.api') as a,patch('marketradar.telegram.time.sleep'):
            send('Connection test')
            self.assertNotIn('parse_mode',a.call_args.args[2])

if __name__=='__main__':unittest.main()
