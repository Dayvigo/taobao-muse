from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch
from taobao.scripts import search as s


def store(number, ident):
    return dict(status="shop_cards", shop_id="1", page_no=number, total_pages=3,
                items=[dict(id=ident, title="小米手環10 NFC", display_cny=210, shop_id="1")])


class ShopBookTest(unittest.TestCase):
    def test_ids_only(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "shops.json"
            data = dict(items=[dict(flags=[], detail=dict(shop_id="1", display_cny=200))],
                        shop_visits=[dict(shop_id="2", status="shop_cards")],
                        discovered_shop_ids=["1", "2", "3"])
            s.save_ids(path, s.read_ids(None), data)
            self.assertEqual(s.read_ids(path), dict(matched=["1"], visited=["2"], pending=["3"]))
            path.write_text(json.dumps(dict(matched=["../shop"], visited=[], pending=[])))
            with self.assertRaises(ValueError):
                s.read_ids(path)

    @patch.object(s.time, "sleep")
    @patch.object(s, "fetch")
    def test_priority_and_pages(self, fetch, sleep):
        fetch.side_effect = [store(1, "11"), store(2, "12"), store(1, "13"),
                             dict(status="empty_shop"), dict(status="empty_shop")]
        d = dict(items=[])
        s.discover_shops(d, "m170", 3, dict(matched=["1"], pending=["2"], visited=["3"]), 3)
        self.assertEqual([v["shop_id"] for v in d["shop_visits"]], ["1","2","3"])
        self.assertEqual([x["id"] for x in d["items"]], ["11", "12"])
        self.assertEqual(d["shop_paging_stop"], "page_not_confirmed")
        self.assertEqual(d["shop_rows"], 2)
        self.assertEqual(fetch.call_args_list[1].args[0], s.ROOT+"/dianpu/1.htm?page=2")

    @patch.object(s.time, "sleep")
    @patch.object(s, "fetch")
    def test_page_stop(self, fetch, sleep):
        fetch.side_effect = [store(1, "11"), dict(status="access_check")]
        d = dict(items=[])
        s.discover_shops(d, "m170", 3, dict(matched=["1"], pending=["2"], visited=[]), 3)
        self.assertEqual(d["collection_stop"], "access_check")
        self.assertEqual(fetch.call_count, 2)

    def test_sku_review_and_currency(self):
        sku = dict(skuId=88, skuName="小米手环10 NFC", price=220, currency="JPY")
        self.assertEqual(s.sku_prices(dict(rate=dict(skuInfo="NFC"), skuList=[sku])), [])
        sku["currency"] = "CNY"
        detail = dict(skus=s.sku_prices(dict(skuList=[sku])))
        self.assertEqual(s.choose_sku(detail, "小米手环10", ["nfc"])["display_cny"], 220)
        self.assertIsNone(s.choose_sku(detail, "小米手环9", ["nfc"]))
        detail["skus"] *= 2
        self.assertIsNone(s.choose_sku(detail, "小米手环10", ["nfc"]))

    @patch.object(s.time, "sleep")
    @patch.object(s, "fetch")
    def test_sku_matching(self, fetch, sleep):
        fetch.return_value = dict(status="detail", id="20", shop="S", market="taobao",
                                  display_cny=219, range_price=False,
                                  skus=[dict(id="22",title="小米手环10 NFC",display_cny=229)])
        report = dict(status="cards",items=[dict(id="20",title="小米手环10/NFC/陶瓷版",url="url",
                                                 display_cny=219,shop="S",market="unknown")])
        s.compare(report, "小米手环10", ["nfc"], [], 1, False, True, "both", True)
        self.assertIn("sku_price_mismatch",report["items"][0]["flags"])
        self.assertEqual(report["quote"]["count"],0)

    @patch.object(s.time, "sleep")
    @patch.object(s, "fetch")
    def test_partial_result_has_no_network_after_check(self, fetch, sleep):
        fetch.side_effect = []
        def live(url, expected=None, shop_id=None, **kw):
            if shop_id == "4":
                return dict(status="access_check")
            if shop_id:
                page = store(1, "2"+shop_id)
                page["items"][0].update(url="url", shop_id=shop_id, shop="S"+shop_id)
                return page
            return dict(status="detail", id=expected, shop="S"+expected[-1], shop_id=expected[-1],
                        display_cny=210, range_price=False, market="taobao")
        fetch.side_effect = live
        r = dict(items=[],status="cards")
        s.discover_shops(r,"小米手环10",5,dict(matched=["1","2","3","4","5"],pending=[],visited=[]),
                         specs=["nfc"],limit=20)
        s.compare(r,"小米手环10",["nfc"],[],0,True,True,"both",True)
        self.assertEqual(fetch.call_count, 7)
        self.assertEqual(r["quote"]["count"], 3)
        self.assertTrue(r["quote"]["partial"])
        self.assertEqual(r["collection_stop"], "access_check")
