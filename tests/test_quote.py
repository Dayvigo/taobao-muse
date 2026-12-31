import unittest
from unittest.mock import patch
from taobao.scripts import search as s


def listing(i, p=300, shop=None):
    row = dict(id=str(i), title="小米手環10 NFC版", shop=shop or str(i), url="url",
               market="taobao", display_cny=p)
    row["detail"] = dict(row, status="detail", range_price=False)
    row["flags"] = []
    return row


class QuoteTest(unittest.TestCase):
    def test_band(self):
        target = s.plan("小米手环10 NFC")
        self.assertIsNone(s.reject_title("小米手環10NFC版", *target))
        for title in ["小米手环10pro NFC", "小米手环11 NFC 小米手环10升级款",
                      "小米手环10/10NFC", "小米手环10 NFC表带", "小米手环10 非NFC",
                      "小米手环10", "小米手环10 NFC 陶瓷"]:
            self.assertTrue(s.reject_title(title, *target), title)

    def test_model(self):
        target = s.plan("罗技g304", "罗技G304", ["无线鼠标"])
        self.assertIsNone(s.reject_title("羅技G304無線滑鼠", *target))
        for title in ["羅技G304X無線滑鼠", "羅技G304無線滑鼠 G304X", "羅技G304無線滑鼠電池"]:
            self.assertTrue(s.reject_title(title, *target))

    def test_prices(self):
        self.assertIn("possible_placeholder", s.price_flags(listing(1, 99999)))
        r = listing(2, 299)
        r["detail"]["display_cny"] = 219
        self.assertIn("price_mismatch", s.price_flags(r))
        r["detail"]["range_price"] = True
        self.assertIn("range_or_unknown", s.price_flags(r))

    def test_median(self):
        rows = [listing(1, 330), listing(1), listing(2, 280), listing(3, 310), listing(4, 280, "3")]
        result = s.summarize(rows, "小米手环10", ["nfc"], "taobao")
        self.assertEqual(result["count"], 3)
        self.assertEqual(result["median_cny"], 310)
        self.assertEqual(result["min_cny"], 280)
        self.assertEqual(result["max_cny"], 330)
        for market, specs in [("tmall", ["nfc"]), ("both", [])]:
            self.assertNotIn("median_cny", s.summarize([listing(i) for i in range(4)], "m170", specs, market))

    @patch.object(s.time, "sleep")
    @patch.object(s, "fetch")
    def test_redirect(self, fetch, sleep):
        r = listing(1)
        fetch.side_effect = [dict(status="redirect", http=301, items=[]),
                             dict(status="cards", items=[r]), r["detail"]]
        result = s.search("小米手环10 NFC", 0, quote_mode=True, all_details=True)
        self.assertEqual(fetch.call_args_list[1].args[1], "小米手环")
        self.assertEqual(result["quote"]["status"], "insufficient_samples")
        self.assertEqual(result["quote"]["count"], 1)

    @patch.object(s, "fetch")
    def test_no_auth_retry(self, fetch):
        fetch.return_value = dict(status="access_check", items=[])
        s.search("小米手环10 NFC", 0)
        fetch.assert_called_once()

    def test_ambiguous_generic(self):
        target = s.plan("罗技M185 无线鼠标")
        self.assertEqual(target, ("罗技m185", ["无线鼠标"]))
        self.assertTrue(s.reject_title("罗技M185无线鼠标M186", *target))
        self.assertTrue(s.reject_title("罗技M185无线鼠标套装", *target))

    def test_spread(self):
        rows = [listing(1, 10), listing(2, 20), listing(3, 40)]
        self.assertTrue(s.summarize(rows, "m170", ["无线鼠标"], "both")["wide_spread"])
