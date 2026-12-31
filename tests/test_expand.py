import unittest
from unittest.mock import patch
from taobao.scripts import search as s


def cards(*ids, page=1):
    return dict(status="cards", page_no=page, total_pages=10, items=[
        dict(id=i, title="小米手環10 NFC", market="unknown", display_cny=299) for i in ids])


class ExpansionTest(unittest.TestCase):
    def test_outliers(self):
        samples = [dict(id=str(i), cny=p) for i, p in enumerate([37, 57.7, 89, 186, 399])]
        out = s.outliers(samples)
        self.assertEqual(out["ids"], ["4"])
        self.assertEqual(out["without_outliers"]["median_cny"], 73.35)
        self.assertEqual(len(samples), 5)
        self.assertEqual(s.outliers(samples[:4])["status"], "need_five_shops")
        self.assertNotIn("median_cny", s.distribution([1, 2]))

    @patch.object(s.time, "sleep")
    @patch.object(s, "fetch")
    def test_dedupe_and_page_guard(self, fetch, sleep):
        other = cards("a", "c")
        other["items"][0]["display_cny"] = 310
        fetch.side_effect = [cards("a", "b"), cards("ignored"), other,
                             dict(status="access_check", items=[])]
        r = s.search("小米手环10 NFC", 3, expand=True, pages=2, quote_mode=True)
        self.assertEqual([x["id"] for x in r["items"]], ["a", "b", "c"])
        self.assertEqual(r["sources"][1]["status"], "page_not_confirmed")
        self.assertEqual(r["duplicates"], 1)
        self.assertIn("listing_price_conflict", r["items"][0]["flags"])
        self.assertEqual(r["collection_stop"], "access_check")
        self.assertEqual(fetch.call_count, 4)

    @patch.object(s.time, "sleep")
    @patch.object(s, "fetch")
    def test_real_page_and_variants(self, fetch, sleep):
        fetch.side_effect = [dict(status="redirect", items=[]), cards("a"), cards("b", page=2),
                             dict(status="access_check", items=[])]
        r = s.search("小米手环10 NFC", 0, expand=True, pages=2)
        self.assertEqual(r["unfiltered_count"], 2)
        self.assertEqual(fetch.call_args_list[1].args[1], "小米手环10")
        self.assertIn("page=2", fetch.call_args_list[2].args[0])

    def test_window_and_sort(self):
        self.assertTrue(s.listing_url("a", "price-des", "200-300").endswith("?priceRange=200-300&sort=price-des"))
        for order, window in [("bad", ""), ("", "1-5&other=x")]:
            with self.assertRaises(ValueError):
                s.listing_url("a", order, window)

    def test_used_condition(self):
        self.assertTrue(s.reject_title("小米手環10 NFC 98新", "小米手环10", ["nfc"]))
