from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest
from taobao.scripts import search as s


class DiscoveryTest(unittest.TestCase):
    def test_separate_categories(self):
        with TemporaryDirectory() as folder:
            first = s.book_for(Path(folder), "手環")
            second = s.book_for(Path(folder), "鼠标")
            s.save_ids(first, s.read_ids(None), dict(discovered_shop_ids=["123"]))
            self.assertEqual(s.read_ids(first)["pending"], ["123"])
            self.assertEqual(s.read_ids(second)["pending"], [])
            self.assertEqual(first, s.book_for(Path(folder), "手环"))
            with self.assertRaises(ValueError):
                s.book_for(Path(folder), "../other")

    def test_family(self):
        self.assertEqual(s.product_family("小米手环9"), "小米手环")
        self.assertEqual(s.product_family("罗技m170"), "罗技")
        self.assertEqual(s.product_family("m170"), "m170")

    def test_properties(self):
        nav = dict(propertyList=[dict(propertyId=1, valueList=[
            dict(valueName="NFC",valueId=2), dict(valueName="bad",valueId="3&x")])])
        opts = s.properties(dict(httpData=dict(navigatorModuleResponse=nav)))
        self.assertEqual(opts, {"1-2":"NFC"})
        self.assertTrue(s.listing_url("abc",prop="1-2").endswith("?pvids=1-2"))
        with self.assertRaises(ValueError):
            s.listing_url("abc",prop="1-2&sort=price-asc")

    @patch.object(s.time, "sleep")
    @patch.object(s, "fetch")
    def test_dynamic_property(self, fetch, sleep):
        def mock(url, q, **kw):
            value = kw.get("prop")
            return dict(status="cards", items=[dict(id="2" if value else "1",display_cny=199)],
                        options={"5-6":"NFC"} if q=="小米手环" else {}, pvids=value)
        fetch.side_effect = mock
        result = s.collect("小米手环9 NFC","小米手环9",["nfc"],None,[],[],1,
                           no_filters=True,discover=True)
        self.assertEqual(len(result["items"]),2)
        self.assertTrue(all("sort=" not in x.args[0] and "priceRange=" not in x.args[0] for x in fetch.call_args_list))
        self.assertTrue(any("pvids=5-6" in x.args[0] for x in fetch.call_args_list))

    @patch.object(s.time, "sleep")
    @patch.object(s, "fetch")
    def test_choose_best_seed(self, fetch, sleep):
        def row(i, sid, title):
            return dict(id=i,shop_id=sid,title=title,url="url", display_cny=123)
        report = dict(discovery=True,items=[row("1","55","小米手環11"),row("2","44","小米手環9Pro"),
                                           row("3","55","小米手環9 NFC")])
        fetch.side_effect = [dict(status="detail",shop_id="55"),dict(status="empty_shop")]
        s.discover_shops(report,"小米手环9",1,specs=["nfc"])
        self.assertEqual(report["shop_visits"][0]["seed_id"],"3")

    @patch.object(s.time, "sleep")
    @patch.object(s, "fetch")
    def test_alternate_sku(self, fetch, sleep):
        fetch.side_effect = [dict(status="detail",shop_id="1",skus=[dict(id="123")],url="link"),
                             dict(status="access_check",url="other")]
        detail = dict(shop_id="2",skus=[])
        checks, stop = s.other_sku_pages(dict(id="8",url=s.ROOT+"/item/ABCD.htm"),detail)
        self.assertEqual(len(checks),2)
        self.assertEqual(stop,"access_check")
        self.assertEqual(detail["skus"],[])

    def test_restrict_alternate(self):
        self.assertEqual(s.fetch("https://example.com/item/ABCD.htm",expected="1",alternate=True)["status"],"invalid_url")

    @patch.object(s.time,"sleep")
    @patch.object(s,"fetch")
    def test_separate_detail_reference(self, fetch, sleep):
        def alt(url, expected, **kw):
            return dict(status="detail",id=expected,shop_id=expected,market="taobao",
                        display_cny=100+int(expected),range_price=False)
        fetch.side_effect=alt
        def case():
            rows = [dict(id=str(i), shop_id=str(i), market="taobao", flags=["price_mismatch"],
                         detail=dict(shop="shop"+str(i),display_cny=100+i),
                         display_cny=200, url=s.ROOT+"/item/ABCD.htm") for i in range(1,4)]
            return dict(items=rows,quote=dict(count=0,status="insufficient_samples"))
        r=case()
        s.corroborate(r,"both")
        self.assertEqual(r["quote"]["count"],0)
        self.assertEqual(r["detail_reference"]["reference_cny"],102)
        self.assertEqual(fetch.call_count,6)
        self.assertTrue(all(x["flags"]==["price_mismatch"] for x in r["items"]))
        r=case()
        r["items"][0]["detail"]["display_cny"]=500
        s.corroborate(r,"both")
        self.assertNotIn("reference_cny",r["detail_reference"])
        fetch.reset_mock()
        fetch.side_effect=[dict(status="access_check")]
        r=case()
        s.corroborate(r,"both")
        self.assertEqual(fetch.call_count,1)
        self.assertEqual(r["detail_stop"],"access_check")
