"""Read public Taobao World product lists or item pages. Python 3.10+, curl."""
import argparse
import json
import math
import re
import subprocess
import time
from datetime import datetime, timezone
from urllib.parse import quote

ROOT = "https://world.taobao.com"
ITEM = re.compile(r"https://world\.taobao\.com/item/[A-Za-z0-9_=-]{4,180}\.htm")


def price(value):
    try:
        n = float(str(value))
        return n if math.isfinite(n) and n > 0 else None
    except ValueError:
        return None


def parse(html, query=None, expected=None):
    match = re.search(r'var\s+b\s*=\s*(?=\{"appData")', html)
    if not match:
        return {"status": "unconfirmed"}
    state = json.JSONDecoder().raw_decode(html, match.end())[0]["loaderData"]
    if query is None:
        data = state["pdp-pc"]["data"]["httpData"]["normalItemResponse"]
        if not data.get("itemExist") or data.get("success") is False:
            return {"status": "unavailable"}
        item = data["item"]
        ident = str(item["itemId"])
        if not ident.isdigit() or (expected and expected != ident):
            return {"status": "id_mismatch"}
        market = item.get("seoItemType")
        p = data.get("itemPrice") or {}
        return dict(status="detail", id=ident, title=item.get("title"),
                    location=item.get("location"), shop=(data.get("seller") or {}).get("shopName"),
                    market=market if market in ("tmall", "taobao") else "unknown",
                    range_price=p.get("hasRangePrice"), original_cny=price(p.get("originalPrice")),
                    display_cny=price(p.get("promotionPrice")) or price(p.get("originalPrice")))
    data = state["taglist-pc"]["data"]
    if data["pageData"]["keyword"] != query:
        return {"status": "keyword_mismatch"}
    rows = data["httpData"]["itemListModuleResponse"]["itemList"]
    items = {}
    for row in rows:
        ident = str(row["itemId"])
        url = ROOT + "/item/" + row["itemIdStr"] + ".htm"
        if not ident.isdigit() or not ITEM.fullmatch(url) or not row.get("itemName"):
            continue
        items.setdefault(ident, dict(id=ident, title=row["itemName"], shop=row.get("shopName"),
                         display_cny=price(row.get("discntPriceYuan")) or price(row.get("priceZKYuanDouble")),
                         market="unknown", url=url))
    return dict(status="cards" if items else "unconfirmed", items=list(items.values()))


def fetch(url, query=None, expected=None):
    report = dict(url=url, checked_utc=datetime.now(timezone.utc).isoformat())
    if query is not None:
        report.update(query=query, items=[])
    if not (ITEM.fullmatch(url) if query is None else url == product_url(query)):
        return dict(report, status="invalid_url")
    try:
        proc = subprocess.run(["curl", "-q", "-sS", "--compressed", "--max-time", "25",
                               "--max-filesize", "8388608", "-w", "\n%{http_code}", url],
                              capture_output=True, timeout=30)
        if proc.returncode:
            return dict(report, status="curl_error", code=proc.returncode)
        body, code = proc.stdout.rsplit(b"\n", 1)
        report["http"] = int(code)
        if code in (b"403", b"429"):
            return dict(report, status="access_check")
        if code.startswith(b"3"):
            return dict(report, status="redirect")
        if code != b"200":
            return dict(report, status="http_error")
        html = body.decode("utf8", "replace")
        if re.search(r"<title[^>]*>[^<]*(?:安全验证|安全驗證|登录|登入|访问受限|captcha)", html, re.I):
            return dict(report, status="access_check")
        report.update(parse(html, query, expected))
    except (OSError, subprocess.TimeoutExpired) as exc:
        report.update(status="curl_error", error=type(exc).__name__)
    except (KeyError, ValueError, TypeError, AttributeError, RecursionError):
        report.update(status="format_changed")
    return report


def product_url(query):
    return ROOT + "/product/" + quote(query, safe="") + ".htm"


def search(query, details, terms=()):
    report = fetch(product_url(query), query)
    if terms and report["status"] == "cards":
        report.update(contains=terms, unfiltered_count=len(report["items"]))
        report["items"] = [r for r in report["items"]
                           if all(t.casefold() in r["title"].casefold() for t in terms)]
        if not report["items"]:
            report["status"] = "no_local_match"
    for row in report["items"][:details]:
        time.sleep(1)
        detail = fetch(row["url"], expected=row["id"])
        row["detail"] = detail
        if detail["status"] != "detail":
            break
        row["market"] = detail["market"]
        a, b = row["display_cny"], detail["display_cny"]
        if a and b and detail["range_price"] is False:
            row["price_match"] = a == b
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("query", nargs="?")
    choice.add_argument("--detail", help="Use the exact item URL from a result")
    parser.add_argument("--details", type=int, default=0, choices=range(21), metavar="0..20")
    parser.add_argument("--contains", action="append", default=[], help="Require text in the returned title")
    args = parser.parse_args()
    if args.detail is not None:
        if not ITEM.fullmatch(args.detail) or args.details or args.contains:
            parser.error("Use --detail with a returned world.taobao.com item URL only")
        result = fetch(args.detail)
    else:
        if not args.query or not args.query.strip() or len(args.query) > 120:
            parser.error("Provide a product keyword of 1..120 characters")
        result = search(args.query.strip(), args.details, args.contains)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
