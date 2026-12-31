import json
import unittest
from unittest.mock import patch
from taobao.scripts import search as s


def card(i):
    return dict(id=str(i), title="小米手環11 NFC", url=s.ROOT + "/item/ABCD.htm",
                shop_id=str(i), shop="store" + str(i), display_cny=300, market="unknown")


def html(data):
    return "var b = " + json.dumps(dict(appData=None, loaderData=data))


class ShopTest(unittest.TestCase):
    def test_guard(self):
        with self.assertRaises(ValueError):
            s.shop_url("../other")
        self.assertEqual(s.fetch("https://example.com/dianpu/1.htm", shop_id="1")["status"], "invalid_url")
        self.assertEqual(s.parse("<script>_____tmd_____/punish</script>", shop_id="1")["status"], "access_check")

    def test_shop(self):
        rows = [dict(itemId=56, itemName="小米手環10 NFC", itemIdStr="ABCD", discntPriceYuan=220)]
        modules = dict(shopListModuleResponse=dict(shopList=[dict(shopId=8, shopName="S")]),
                       itemListModuleResponse=dict(itemList=rows + rows))
        page = html({"shop-pc":dict(data=dict(httpData=modules))})
        self.assertEqual(s.parse(page, shop_id="2")["status"], "shop_mismatch")
        result = s.parse(page, shop_id="8")
        self.assertEqual(len(result["items"]), 1)
        self.assertEqual(result["items"][0]["shop"], "S")
        self.assertEqual(result["items"][0]["display_cny"], 220)

    def test_related(self):
        normal = dict(itemExist=True, item=dict(itemId=20),seller=dict(shopId=1))
        rows = [dict(itemId=56, itemName="小米手環10 NFC", itemIdStr="ABCD", discntPriceYuan=220)]
        modules = dict(normalItemResponse=normal, relatedItemModuleResponse=dict(itemList=rows))
        page = html({"pdp-pc":dict(data=dict(httpData=modules))})
        result = s.parse(page, expected="20")
        self.assertEqual(result["shop_url"], s.shop_url("1"))
        self.assertEqual(result["related"][0]["id"], "56")

    @patch.object(s.time, "sleep")
    @patch.object(s, "fetch")
    def test_access_stop(self, fetch, sleep):
        report = dict(items=[card(1),card(2)])
        fetch.side_effect = [dict(status="detail",shop_id="1"),dict(status="access_check")]
        s.discover_shops(report, "小米手环9", 2)
        self.assertEqual(report["collection_stop"], "access_check")
        self.assertEqual(fetch.call_count, 2)

    @patch.object(s.time, "sleep")
    @patch.object(s, "fetch")
    @patch.object(s, "collect")
    def test_two_models(self, collect, fetch, sleep):
        collect.return_value = dict(status="cards", items=[card(i) for i in range(1,4)])
        def get(url, query=None, expected=None, shop_id=None):
            if shop_id:
                row = dict(card(shop_id), id="9"+shop_id, title="小米手環9 NFC")
                return dict(status="shop_cards",items=[row])
            sid = expected[-1]
            return dict(status="detail", id=expected, shop_id=sid, shop="store"+sid,
                        display_cny=300, range_price=False, market="taobao")
        fetch.side_effect = get
        result = s.search("小米手环10 NFC", 0, quote_mode=True, all_details=True, expand=True,
                          no_filters=True, shops=3, also_model="小米手环9")
        self.assertEqual(result["quote"]["count"], 0)
        self.assertEqual(result["comparison"]["quote"]["reference_cny"], 300)
        self.assertEqual(len(result["shop_visits"]), 3)
        self.assertEqual(fetch.call_count, 8)
