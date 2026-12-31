import json
import unittest
from unittest.mock import patch
from taobao.scripts import search as s


def html(page, data):
    return "var b = " + json.dumps({"appData": None, "loaderData": {page: {"data": data}}})


class OfficialTest(unittest.TestCase):
    def test_list(self):
        row = dict(itemId=123, itemIdStr="ABCD", itemName="商品", discntPriceYuan=19,
                   priceCurrency="JPY", priceZKYuanDoubleWorld=390)
        body = html("taglist-pc", dict(pageData=dict(keyword="品"),
                    httpData=dict(itemListModuleResponse=dict(itemList=[row, row]))))
        r = s.parse(body, "品")
        self.assertEqual(len(r["items"]), 1)
        self.assertEqual(r["items"][0]["display_cny"], 19)
        self.assertEqual(r["items"][0]["market"], "unknown")
        self.assertEqual(s.parse(body, "別")["status"], "keyword_mismatch")

    def test_detail(self):
        obj = dict(itemExist=True, item=dict(itemId=123, seoItemType="taobao"),
                   itemPrice=dict(promotionPrice="12.50"))
        body = html("pdp-pc", dict(httpData=dict(normalItemResponse=obj)))
        self.assertEqual(s.parse(body, expected="124")["status"], "id_mismatch")
        self.assertEqual(s.parse(body, expected="123")["display_cny"], 12.5)
        self.assertEqual(s.parse(body)["market"], "taobao")

    @patch.object(s.subprocess, "run")
    def test_no_redirect(self, run):
        self.assertEqual(s.fetch("https://example.org/item/ABCD.htm")["status"], "invalid_url")
        run.assert_not_called()
        run.return_value.returncode = 0
        run.return_value.stdout = b"\n301"
        self.assertEqual(s.search("test", 1)["status"], "redirect")
        run.assert_called_once()

    @patch.object(s.time, "sleep")
    @patch.object(s, "fetch")
    def test_filter_compare_stop(self, fetch, sleep):
        rows = [dict(id=str(i), title=t, url="url", display_cny=10)
                for i, t in enumerate(["other", "nfc", "NFC2", "NFC3"])]
        fetch.side_effect = [dict(status="cards", items=rows),
                             dict(status="detail", market="tmall", display_cny=12, range_price=False),
                             dict(status="access_check")]
        result = s.search("sample", 3, ["NFC"])
        self.assertEqual(len(result["items"]), 3)
        self.assertFalse(result["items"][0]["price_match"])
        self.assertNotIn("detail", result["items"][2])
