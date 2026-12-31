"""Read public Taobao World product lists or item pages. Python 3.10+, curl."""
import argparse
import json
import math
import statistics
import unicodedata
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


def norm(value):
    value = unicodedata.normalize("NFKC", value).casefold()
    value = value.translate(str.maketrans("環羅無線標準裝帶電機鍵盤體舊適護殼聯動軸藍", "环罗无线标准装带电机键盘体旧适护壳联动轴蓝"))
    return re.sub(r"\s+", "", value.replace("滑鼠", "鼠标").replace("錶", "表"))


BAND = re.compile(r"小米手环(\d{1,2})(pro|max|lite|active|青春版)?", re.I)
EXCLUDE = re.compile(r"二手|翻新|拆封|拆包|故障|瑕疵|维修|維修|回收|定金|订金|訂金|尾款|租赁|套装|套組|礼包|禮盒|联名|定製|定制|替换|替換|配件|保护膜|保護貼|保护壳|脚贴|腳貼|脚垫|腳墊|微动|小板|收納|收纳|充电器|充电线|表带|腕带|護腕|护腕|电池|原神|非原装|仿制")
EDITIONS = ("pro", "max", "lite", "active", "ultra", "plus", "mini", "青春版", "陶瓷", "标准", "nfc")


def plan(query, model=None, specs=()):
    """Keep the original target even if the public index requires a shorter keyword."""
    q = norm(query)
    m = BAND.fullmatch(norm(model or "")) if model else BAND.match(q)
    specs = list(dict.fromkeys(norm(s) for s in specs))
    if m:
        model = m.group()
        suffix = q.removeprefix(model) if q.startswith(model) else ""
        if suffix:
            specs.append(suffix.removesuffix("版") or suffix)
    if not model and not specs:
        parts = query.split()
        if len(parts) > 1 and re.search(r"[a-z]+\d{2,}", norm(parts[0])):
            model, specs = parts[0], [norm(x) for x in parts[1:]]
    return norm(model or ""), list(dict.fromkeys(specs))


def alternate(query, model, base):
    if base:
        return base
    if BAND.fullmatch(model):
        return "小米手环"
    parts = query.split()
    if len(parts) > 1:
        return parts[0]
    return model or None


def reject_title(title, model, specs):
    t = norm(title)
    if EXCLUDE.search(t) or t.startswith(("适用", "适配", "兼容")):
        return "accessory_condition_or_bundle"
    if model:
        if model not in t or (model[0].isascii() and not re.search(r"(?<![a-z0-9])" + re.escape(model), t)):
            return "model_mismatch"
        if BAND.fullmatch(model):
            versions = {x.group() for x in BAND.finditer(t)}
            if versions != {model} or re.search(r"\d(?:pro)?[/、或](?:\d|nfc)|手环\d+升级款|手环\d+升級款|貼膜|贴膜|钢化|鋼化|底座|手环带", t):
                return "ambiguous_model"
        elif re.search(re.escape(model) + r"[a-z0-9+]", t):
            # A declared spec can follow the model without whitespace.
            for tail in t.split(model)[1:]:
                if re.match("[a-z0-9+]", tail) and not any(tail.startswith(s) for s in specs):
                    return "variant"
        if re.search(r"\d[/、]\w*\d", t):
            return "ambiguous_model"
        code = re.search(r"[a-z]+\d{3,}[a-z]*$", model)
        if code and any(other != code.group() for other in re.findall(r"[a-z]+\d{3,}[a-z]*", t)):
            return "ambiguous_model"
        if model.endswith("g304") and "304x" in t:
            return "variant"
        if any(v in t and v not in model and not any(v in s for s in specs) for v in EDITIONS):
            return "variant"
    for s in specs:
        if s not in t or ("nfc" in s and re.search("无nfc|非nfc|不支持nfc|不带nfc|不含nfc", t)):
            return "spec_mismatch"
        if re.fullmatch(r"\d+(?:gb?|tb?)", s):
            sizes = set(re.findall(r"\d+(?:gb?|tb?)", t))
            if sizes != {s}:
                return "ambiguous_capacity"
    return None


def price_flags(row):
    d = row.get("detail", {})
    flags = []
    a, b = row.get("display_cny"), d.get("display_cny")
    if any(p and (p >= 99999 or p in (9999, 8888, 6666, 0.01)) for p in (a, b)):
        flags.append("possible_placeholder")
    if d.get("status") != "detail" or d.get("id") != row["id"]:
        flags.append("detail_unverified")
    else:
        if d.get("range_price") is not False:
            flags.append("range_or_unknown")
        if not a or not b:
            flags.append("missing_price")
        elif a != b:
            flags.append("price_mismatch")
        if d.get("market") not in ("taobao", "tmall"):
            flags.append("unknown_market")
        if not d.get("shop") or (row.get("shop") and norm(row["shop"]) != norm(d["shop"])):
            flags.append("shop_unverified")
    return flags


def summarize(rows, model, specs, market):
    used, shops, ids = [], set(), set()
    for row in rows:
        flags = row["flags"]
        if not model or not specs or not any(c.isdigit() for c in model):
            flags.append("target_incomplete")
        if market != "both" and row["market"] != market:
            flags.append("different_market")
        if flags:
            continue
        d = row["detail"]
        shop = norm(d["shop"])
        if row["id"] in ids or shop in shops:
            flags.append("duplicate_id_or_shop")
            continue
        ids.add(row["id"])
        shops.add(shop)
        used.append(dict(id=row["id"], shop=d["shop"], market=d["market"],
                         cny=d["display_cny"], url=row["url"]))
    values = [r["cny"] for r in used]
    result = dict(model=model, specs=specs, market=market, count=len(used), samples=used,
                  basis="listing_title_and_matched_display_prices", status="insufficient_samples")
    if not model or not specs or not any(c.isdigit() for c in model):
        result["status"] = "target_incomplete"
    elif len(values) >= 3:
        result.update(status="ok", wide_spread=max(values) >= 3 * min(values),
                      median_cny=round(statistics.median(values), 2),
                      min_cny=min(values), max_cny=max(values), mean_cny=round(statistics.mean(values), 2))
    return result


def search(query, details, terms=(), *, quote_mode=False, model=None, specs=(),
           market="both", base=None, exact=False, all_details=False):
    model, specs = plan(query, model, specs)
    report = fetch(product_url(query), query)
    alt = alternate(query, model, base)
    local = list(terms)
    if not exact and report["status"] == "redirect" and alt and alt != query:
        first = report
        time.sleep(1)
        report = fetch(product_url(alt), alt)
        report["fallback_from"] = {k: first.get(k) for k in ("query", "http", "status", "url")}
        if not BAND.fullmatch(model):
            local.extend(query.split())
    report["requested_query"] = query
    report["filters"] = dict(model=model, specs=specs)
    if report["status"] == "cards":
        report["unfiltered_count"] = len(report["items"])
        if local:
            report["contains"] = local
        keep, excluded = [], []
        for r in report["items"]:
            reason = reject_title(r["title"], model, specs) if model or specs else None
            if not all(norm(t) in norm(r["title"]) for t in local):
                reason = "contains_mismatch"
            if reason:
                excluded.append(dict(id=r["id"], title=r["title"], reason=reason))
            else:
                keep.append(r)
        report.update(items=keep, excluded=excluded)
        if not keep:
            report["status"] = "no_local_match"
    for row in report["items"][:20 if all_details else details]:
        time.sleep(1)
        detail = fetch(row["url"], expected=row["id"])
        row["detail"] = detail
        if detail["status"] != "detail":
            report["detail_stop"] = detail["status"]
            break
        row["market"] = detail["market"]
        a, b = row["display_cny"], detail["display_cny"]
        if a and b and detail["range_price"] is False:
            row["price_match"] = a == b
    for row in report["items"]:
        row["flags"] = price_flags(row)
    report["market_counts"] = {k: sum(r.get("market") == k for r in report["items"])
                               for k in ("taobao", "tmall", "unknown")}
    if quote_mode:
        report["quote"] = summarize(report["items"], model, specs, market)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("query", nargs="?")
    choice.add_argument("--detail", help="Use the exact item URL from a result")
    parser.add_argument("--details", type=int, default=0, choices=range(21), metavar="0..20")
    parser.add_argument("--contains", action="append", default=[], help="Require text in the returned title")
    parser.add_argument("--quote", action="store_true", help="Compare at least 3 verified shops")
    parser.add_argument("--model", help="Exact model string in listing titles")
    parser.add_argument("--spec", action="append", default=[], help="Required specification (repeatable)")
    parser.add_argument("--market", choices=["both", "taobao", "tmall"], default="both")
    parser.add_argument("--all-details", action="store_true", help="Check up to 20 filtered listings")
    parser.add_argument("--base", help="Alternative keyword for redirected searches")
    parser.add_argument("--exact", action="store_true", help="Disable fallback on redirect")
    args = parser.parse_args()
    if any(not s.strip() or len(s) > 120 for s in [args.model, args.base, *args.spec, *args.contains] if s is not None):
        parser.error("Use non-empty terms up to 120 characters")
    if args.detail is not None:
        if not ITEM.fullmatch(args.detail) or args.details or args.contains or args.quote or args.all_details or args.model or args.spec or args.base or args.exact or args.market != "both":
            parser.error("Use --detail with a returned world.taobao.com item URL only")
        result = fetch(args.detail)
    else:
        if not args.query or not args.query.strip() or len(args.query) > 120:
            parser.error("Provide a product keyword of 1..120 characters")
        result = search(args.query.strip(), args.details, args.contains, quote_mode=args.quote,
                        model=args.model, specs=args.spec, market=args.market, base=args.base,
                        exact=args.exact, all_details=args.all_details or (args.quote and not args.details))
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
