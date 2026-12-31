import unittest
from unittest.mock import patch
from taobao.scripts import search as s


def result(ids=("1", "2")):
    return dict(status="cards", page_no=1, sort="sales-des", price_window="",
                items=[dict(id=i, shop="shop", market="unknown", title="小米手環10 NFC",
                            display_cny=300) for i in ids])


class RegionTest(unittest.TestCase):
    def test_allowlist(self):
        self.assertEqual(s.product_url("x","sg"), "https://sg.world.taobao.com/product/x.htm")
        with self.assertRaises(ValueError):
            s.product_url("x", "attacker.example")
        self.assertEqual(s.fetch("https://example.com/product/x.htm","x")["status"],"invalid_url")

    def test_scripts(self):
        self.assertEqual(s.spellings("小米手環9"), ["小米手环9", "小米手環9"])
        self.assertEqual(s.spellings("罗技无线鼠标"), ["罗技无线鼠标", "羅技無線滑鼠"])
        self.assertEqual(s.spellings("M170"), ["M170"])

    @patch.object(s.time, "sleep")
    @patch.object(s, "fetch", side_effect=lambda *a, **kw: result())
    def test_no_filters(self, fetch, sleep):
        r = s.search("小米手环10 NFC",0,expand=True,regional=True,no_filters=True)
        self.assertEqual(r["unfiltered_count"],2)
        self.assertEqual(len(r["items"]),2)
        self.assertEqual(sum(v["new_ids"] for v in r["region_counts"].values()), 2)
        self.assertEqual(r["duplicates"], 2 * (len(r["sources"])-1))
        self.assertTrue(all("?" not in call.args[0] for call in fetch.call_args_list))
        self.assertTrue(any("sg.world" in call.args[0] for call in fetch.call_args_list))
        self.assertEqual(r["skipped_repeats"]["region:小米手环10"],10)
        self.assertEqual(r["sources"][1]["same_order_as"],0)

    @patch.object(s.time, "sleep")
    @patch.object(s, "fetch", side_effect=lambda *a, **kw: result())
    def test_parameters_ignored(self, fetch, sleep):
        r = s.search("小米手环10 NFC",0,expand=True,windows=["200-300","300-400"])
        self.assertEqual(r["skipped_repeats"],{"sort":1,"window":4})
        self.assertEqual(r["parameter_mismatches"],4)
        self.assertEqual(r["sources"][-1]["new_ids"],0)

    @patch.object(s.time, "sleep")
    @patch.object(s, "fetch")
    def test_changed_order(self, fetch, sleep):
        fetch.side_effect = [result(), result(), result(("2","1")), result(("2","3"))]
        r = s.search("abc",0,expand=True)
        self.assertFalse(r["skipped_repeats"])
        self.assertEqual(r["unfiltered_count"],3)
        self.assertIsNone(r["sources"][2]["same_order_as"])
