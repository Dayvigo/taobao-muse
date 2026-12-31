"""Read public Taobao World product lists or item pages. Python 3.10+, curl."""
import argparse
import json
import math
from pathlib import Path
import tempfile
import statistics
import unicodedata
import re
import subprocess
import time
from datetime import datetime, timezone
from urllib.parse import quote

ROOT = "https://world.taobao.com"
REGIONS = ("world", "my", "sg", "vn", "mo", "jp", "au", "kr", "th", "nz", "ca", "ph", "kh")
TRAD = "環羅無線標準裝帶電機鍵盤體舊適護殼聯動軸藍錶"
SIMPLE = "环罗无线标准装带电机键盘体旧适护壳联动轴蓝表"
SKU_ROOTS = ("https://www.taobao.com/list/item/", ROOT + "/lang/en-us/item/")
ITEM = re.compile(r"https://world\.taobao\.com/item/[A-Za-z0-9_=-]{4,180}\.htm")


def price(value):
    try:
        n = float(str(value))
        return n if math.isfinite(n) and n > 0 else None
    except ValueError:
        return None


def numeric_id(value):
    return str(value) if re.fullmatch(r"[1-9][0-9]{0,23}", str(value)) else None


def shop_url(ident, page=1):
    if not numeric_id(ident):
        raise ValueError("invalid shop ID")
    if page not in range(1, 9):
        raise ValueError("invalid shop page")
    return ROOT + "/dianpu/" + str(ident) + ".htm" + (f"?page={page}" if page > 1 else "")


def cards_from_rows(rows, shop_id=None, shop_name=None):
    items = {}
    for row in rows:
        if not isinstance(row, dict) or not row.get("itemIdStr") or not numeric_id(row.get("itemId")):
            continue
        ident = str(row["itemId"])
        url = ROOT + "/item/" + row["itemIdStr"] + ".htm"
        if not ident.isdigit() or not ITEM.fullmatch(url) or not row.get("itemName"):
            continue
        items.setdefault(ident, dict(id=ident, title=row["itemName"], shop=shop_name or row.get("shopName"),
                         shop_id=shop_id or numeric_id(row.get("shopId")),
                         display_cny=price(row.get("discntPriceYuan")) or price(row.get("priceZKYuanDouble")),
                         market="unknown", url=url))
    return list(items.values())


def properties(data):
    """Only use numeric filters published in the current catalog."""
    result = {}
    nav = data["httpData"].get("navigatorModuleResponse") or {}
    for prop in nav.get("propertyList") or []:
        key = numeric_id(prop.get("propertyId"))
        for entry in prop.get("valueList") or []:
            token = numeric_id(entry.get("valueId"))
            label = entry.get("valueName")
            if key and token and isinstance(label, str) and label.strip():
                result[key + "-" + token] = label[:80]
    return result


def product_family(model):
    if BAND.fullmatch(model):
        return "小米手环"
    return re.sub(r"[a-z]*\d[\da-z.+-]*$", "", model) or model


def book_for(directory, category):
    key = norm(category)
    if not re.fullmatch(r"[\w-]{1,60}", key):
        raise ValueError("Invalid category: use a short name without paths")
    return directory / ("shops-" + key + ".json")


def facet_routes(query, options, specs, model):
    target = norm(query) == model
    def rank(k):
        label = norm(options[k]).replace("測", "测").replace("監", "监")
        if label in specs:
            return 0
        if label in ("防水", "心率监测", "睡眠监测", "miui"):
            return 2
        if "ios" in label or "android" in label:
            return 1
        return 3
    order = sorted(options, key=rank)
    return [(query, "", "", "world", "property:" + key)
            for key in order[:(12 if target else 4)]]


def other_sku_pages(row, detail):
    """Never derive an SKU price from a review, a different product or a currency conversion."""
    token = row["url"].split("/")[-1]
    checks = []
    for base in SKU_ROOTS:
        time.sleep(1)
        alt = fetch(base + token, expected=row["id"], alternate=True)
        checks.append(dict(url=alt["url"], status=alt["status"], http=alt.get("http"),
                           priced_skus=len(alt.get("skus", []))))
        if alt["status"] in ("access_check", "curl_error", "http_error", "unconfirmed"):
            return checks, alt["status"]
        if alt.get("skus") and alt.get("shop_id") and alt["shop_id"] == detail.get("shop_id"):
            detail["skus"] = alt["skus"]
            detail["sku_source"] = alt["url"]
            break
    return checks, None


def parse(html, query=None, expected=None, shop_id=None):
    if "_____tmd_____/punish" in html or "x5secdata=" in html and "sessionStorage.x5referer" in html:
        return {"status": "access_check"}
    match = re.search(r'var\s+b\s*=\s*(?=\{"appData")', html)
    if not match:
        return {"status": "unconfirmed"}
    state = json.JSONDecoder().raw_decode(html, match.end())[0]["loaderData"]
    if shop_id is not None:
        modules = state["shop-pc"]["data"]["httpData"]
        shops = modules["shopListModuleResponse"]["shopList"]
        if len(shops) != 1 or numeric_id(shops[0].get("shopId")) != shop_id:
            return {"status": "shop_mismatch"}
        name = shops[0]["shopName"]
        listing = modules["itemListModuleResponse"]
        if listing.get("success") is False:
            return {"status": "shop_unavailable"}
        items = cards_from_rows(listing.get("itemList") or [], shop_id, name)
        return dict(status="shop_cards" if items else "empty_shop", items=items,
                    shop_id=shop_id, shop=name, page_no=(listing.get("page") or {}).get("pageNo"), total_pages=(listing.get("page") or {}).get("totalPages"))
    if query is None:
        modules = state["pdp-pc"]["data"]["httpData"]
        data = modules["normalItemResponse"]
        if not data.get("itemExist") or data.get("success") is False:
            return {"status": "unavailable"}
        item = data["item"]
        ident = str(item["itemId"])
        if not ident.isdigit() or (expected and expected != ident):
            return {"status": "id_mismatch"}
        market = item.get("seoItemType")
        p = data.get("itemPrice") or {}
        sid = numeric_id((data.get("seller") or {}).get("shopId"))
        related = []
        for key in ("itemListModuleResponse", "relatedItemModuleResponse", "recommendItemModuleResponse"):
            related.extend(cards_from_rows((modules.get(key) or {}).get("itemList") or []))
        return dict(status="detail", id=ident, title=item.get("title"),
                    skus=sku_prices(data), shop_id=sid, shop_url=shop_url(sid) if sid else None,
                    shop_link_present=bool(sid and shop_url(sid) in html),
                    related=[x for x in related if x["id"] != ident],
                    location=item.get("location"), shop=(data.get("seller") or {}).get("shopName"),
                    market=market if market in ("tmall", "taobao") else "unknown",
                    range_price=p.get("hasRangePrice"), original_cny=price(p.get("originalPrice")),
                    display_cny=price(p.get("promotionPrice")) or price(p.get("originalPrice")))
    data = state["taglist-pc"]["data"]
    if norm(data["pageData"]["keyword"]) != norm(query):
        return {"status": "keyword_mismatch"}
    rows = data["httpData"]["itemListModuleResponse"]["itemList"]
    items = cards_from_rows(rows)
    page = data["httpData"]["itemListModuleResponse"].get("page") or {}
    return dict(status="cards" if items else "unconfirmed", items=items,
                page_no=page.get("pageNo"), total_pages=page.get("totalPages"),
                options=properties(data), pvids=data["pageData"].get("pvids"),
                sort=data["pageData"].get("sort"), price_window=data["pageData"].get("priceRange"))


def fetch(url, query=None, expected=None, *, shop_id=None, order="", window="", page=1, region="world", prop="", alternate=False):
    report = dict(url=url, checked_utc=datetime.now(timezone.utc).isoformat())
    if query is not None:
        report.update(query=query, items=[])
    if alternate:
        valid = bool(expected and any(url.startswith(base) and ITEM.fullmatch(ROOT + "/item/" + url[len(base):])
                                      for base in SKU_ROOTS))
    elif shop_id is not None:
        valid = query is None and numeric_id(shop_id) and url == shop_url(shop_id, page)
    else:
        valid = ITEM.fullmatch(url) if query is None else url == listing_url(query, order, window, page, region, prop)
    if not valid:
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
        report.update(parse(html, query, expected, shop_id))
    except (OSError, subprocess.TimeoutExpired) as exc:
        report.update(status="curl_error", error=type(exc).__name__)
    except (KeyError, ValueError, TypeError, AttributeError, RecursionError):
        report.update(status="format_changed")
    return report


def product_url(query, region="world"):
    if region not in REGIONS:
        raise ValueError("unlisted region")
    root = ROOT if region == "world" else f"https://{region}.world.taobao.com"
    return root + "/product/" + quote(query, safe="") + ".htm"


def norm(value):
    value = unicodedata.normalize("NFKC", value).casefold()
    value = value.translate(str.maketrans(TRAD, SIMPLE))
    return re.sub(r"\s+", "", value.replace("滑鼠", "鼠标").replace("錶", "表"))


BAND = re.compile(r"小米手环(\d{1,2})(pro|max|lite|active|青春版)?", re.I)
EXCLUDE = re.compile(r"二手|中古|[789]\d?成?新|拆机|拆機|翻新|拆封|拆包|故障|瑕疵|维修|維修|回收|定金|订金|訂金|尾款|租赁|套装|套組|礼包|禮盒|联名|定製|定制|替换|替換|配件|保护膜|保護貼|保护壳|脚贴|腳貼|脚垫|腳墊|微动|小板|收納|收纳|充电器|充电线|表带|腕带|護腕|护腕|电池|原神|非原装|仿制")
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
    flags = ["listing_price_conflict"] if row.get("listing_price_conflict") else []
    if row.get("shop_id") and row["shop_id"] != d.get("shop_id"):
        flags.append("shop_id_unverified")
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


SORTS = ("sales-des", "price-asc", "price-des", "credit-des")


def listing_url(query, order="", window="", page=1, region="world", prop=""):
    params = []
    if prop:
        if not re.fullmatch(r"[0-9]{1,24}-[0-9]{1,24}", prop):
            raise ValueError("Invalid property")
        params.append("pvids=" + prop)
    if window:
        if not re.fullmatch(r"[0-9]{1,7}-[0-9]{1,7}", window):
            raise ValueError("invalid price window")
        params.append("priceRange=" + window)
    if order:
        if order not in SORTS:
            raise ValueError("invalid sort")
        params.append("sort=" + order)
    if page != 1:
        if page not in range(2, 6):
            raise ValueError("invalid page")
        params.append("page=" + str(page))
    return product_url(query, region) + ("?" + "&".join(params) if params else "")


def spellings(term):
    # Small deterministic dictionary for the supported product terms.
    simple = term.translate(str.maketrans(TRAD, SIMPLE)).replace("滑鼠", "鼠标")
    traditional = simple.translate(str.maketrans(SIMPLE, TRAD)).replace("鼠標", "滑鼠")
    return list(dict.fromkeys([simple, traditional]))


def regional_routes(key, specs):
    joined = key + "".join(specs)
    targets = [key, joined, joined + "版"] if specs else [key]
    for i, term in enumerate(targets):
        forms = spellings(term)
        for form in forms:
            yield form, "", "", "world", "script"
        # Rotate the first regional host so identical results do not always
        # prevent the same countries from being sampled.
        group = REGIONS[1:]
        offset = (4 * i) % len(group)
        for j, region in enumerate(group[offset:] + group[:offset]):
            yield forms[j % len(forms)], "", "", region, "region:" + term
    if BAND.fullmatch(key):
        number = key.removeprefix("小米手环")
        for phrase in ("小米智能手环" + number, key + "正品", "手环" + number + "nfc",
                       "小米手环nfc", "小米手环nfc版", key + "代"):
            if "nfc" in phrase and "nfc" not in specs:
                continue
            for form in spellings(phrase):
                yield form, "", "", "world", "script"


def collect(query, model, specs, base, extras, windows, pages, regional=False, no_filters=False, discover=False):
    key = model or norm(query)
    variants = [query, base, key, norm(query), key + "".join(specs), *extras]
    if BAND.fullmatch(key):
        variants += [key + "".join(specs) + "版", "小米手环"]
    if discover:
        family = product_family(key)
        variants.extend([family, family + "".join(specs), key + "正品"])
        if BAND.fullmatch(key):
            variants.extend(["小米智能手环" + key[4:], "小米运动手环"])
    routes = [(q, "", "", "world", "keyword") for q in variants if q and len(q) <= 120]
    if not no_filters:
        routes += [(key, order, "", "world", "sort") for order in SORTS[1:]]
        routes += [(key, order, w, "world", "window") for w in windows for order in SORTS[:3]]
    if regional:
        for term in (query, *extras):
            routes.extend((form, "", "", "world", "script") for form in spellings(term))
        routes.extend(regional_routes(key, specs))
    sources, rows, fingerprints, streaks = [], {}, {}, {}
    skipped, visited = {}, set()
    stop = None
    paging = pages
    labels = {}
    for q, order, window, region, group in routes:
        prop = group.split(":", 1)[1] if group.startswith("property:") else ""
        route = (q, order, window, region, prop)
        if route in visited or len(q) > 120:
            continue
        visited.add(route)
        adaptive = group in ("sort", "window") or group.startswith("region:")
        if prop and streaks.get(("ignored",q),0) >= 2:
            skipped["property:" + q] = skipped.get("property:" + q,0) + 1
            continue
        if adaptive and streaks.get(group, 0) >= 2:
            skipped[group] = skipped.get(group, 0) + 1
            continue
        for number in range(1, paging + 1):
            if len(sources) >= (48 if regional else 32):
                stop = "source_limit"
                break
            if sources:
                time.sleep(1)
            url = listing_url(q, order, window, number, region, prop)
            result = fetch(url, q, order=order, window=window, page=number, region=region, prop=prop)
            options = result.pop("options", {})
            if discover and group == "keyword" and q in (key, product_family(key)) and options:
                labels[q] = options
                routes.extend(facet_routes(q, options, specs, model))
            entry = {k: v for k, v in result.items() if k != "items"}
            entry.update(region=region, group=group, requested_page=number,
                         requested_sort=order, requested_window=window,
                         returned=len(result["items"]), new_ids=0, accepted=0)
            if prop:
                entry.update(requested_property=prop, property_name=labels[q][prop])
            sources.append(entry)
            if result["status"] in ("redirect", "keyword_mismatch", "no_results"):
                break
            if result["status"] != "cards":
                stop = result["status"]
                break
            ids = tuple(row["id"] for row in result["items"])
            first = fingerprints.setdefault(ids, len(sources)-1)
            duplicate = first != len(sources)-1
            entry["same_order_as"] = first if duplicate else None
            entry["parameters_match"] = ((not order or result.get("sort") == order)
                                         and (not window or result.get("price_window") == window)
                                         and (number == 1 or result.get("page_no") == number)
                                         and (not prop or result.get("pvids") == prop))
            if prop:
                ignored = duplicate and not entry["parameters_match"]
                streaks["ignored",q] = streaks.get(("ignored",q),0) + 1 if ignored else 0
            if number > 1 and result.get("page_no") != number:
                entry["status"] = "page_not_confirmed"
                paging = 1
                break
            if adaptive:
                previous, count = streaks.get((group, "ids")), streaks.get(group, 0)
                streaks[group] = (count + 1 if previous == ids else 1) if duplicate else 0
                streaks[group, "ids"] = ids
            for row in result["items"]:
                ident = row["id"]
                if ident not in rows:
                    rows[ident] = dict(row, source_indexes=[])
                    entry["new_ids"] += 1
                existing = rows[ident]
                existing["source_indexes"].append(len(sources) - 1)
                if row["display_cny"] != existing["display_cny"]:
                    existing["listing_price_conflict"] = True
                entry["accepted"] += 1
            if not entry["new_ids"] or (result.get("total_pages") or 999) <= number:
                break
        if stop:
            break
    per_region = {}
    for entry in sources:
        counts = per_region.setdefault(entry["region"], dict(requests=0, cards=0, new_ids=0))
        counts["requests"] += 1
        counts["cards"] += entry["accepted"]
        counts["new_ids"] += entry["new_ids"]
    report = dict(query=query, sources=sources, items=list(rows.values()), region_counts=per_region,
                  regional=regional, no_filters=no_filters, skipped_repeats=skipped,
                  parameter_mismatches=sum(e.get("parameters_match") is False for e in sources),
                  status="cards" if rows else (stop or "no_confirmed_list"),
                  duplicates=sum(e["accepted"] for e in sources) - len(rows))
    if stop:
        report["collection_stop"] = stop
    return report


def distribution(values):
    result = dict(count=len(values))
    if len(values) >= 3:
        result.update(median_cny=round(statistics.median(values), 2),
                      min_cny=min(values), max_cny=max(values),
                      mean_cny=round(statistics.mean(values), 2))
    return result


def outliers(samples):
    values = [r["cny"] for r in samples]
    result = dict(method="inclusive_iqr_1.5", status="need_five_shops", ids=[])
    if len(values) < 5:
        return result
    low, _, high = statistics.quantiles(values, n=4, method="inclusive")
    margin = (high - low) * 1.5
    keep = []
    for sample in samples:
        if low - margin <= sample["cny"] <= high + margin:
            keep.append(sample["cny"])
        else:
            result["ids"].append(sample["id"])
    result.update(status="checked", lower_cny=round(low - margin, 2),
                  upper_cny=round(high + margin, 2), without_outliers=distribution(keep))
    return result


def summarize(rows, model, specs, market):
    used, shops, ids = [], set(), set()
    shop_ids = set()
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
        if row["id"] in ids or shop in shops or d.get("shop_id") in shop_ids:
            flags.append("duplicate_id_or_shop")
            continue
        ids.add(row["id"])
        shops.add(shop)
        if d.get("shop_id"):
            shop_ids.add(d["shop_id"])
        used.append(dict(id=row["id"], shop=d["shop"], market=d["market"],
                         cny=d["display_cny"], url=row["url"]))
    values = [r["cny"] for r in used]
    result = dict(model=model, specs=specs, market=market, count=len(used), samples=used,
                  basis="listing_title_and_matched_display_prices", status="insufficient_samples")
    if not model or not specs or not any(c.isdigit() for c in model):
        result["status"] = "target_incomplete"
    elif len(values) >= 3:
        result.update(distribution(values))
        result.update(status="ok", wide_spread=max(values) >= 3 * min(values),
                      primary="median_cny", reference_cny=result["median_cny"],
                      outlier_analysis=outliers(used))
    return result


def read_ids(path):
    groups = {"matched": [], "pending": [], "visited": []}
    if path and path.exists():
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict) or set(data) != set(groups):
            raise ValueError("Expected matched, pending and visited arrays")
        seen = set()
        for group in groups:
            if not isinstance(data[group], list):
                raise ValueError("Invalid shop list")
            for sid in data[group]:
                if not isinstance(sid, str) or not numeric_id(sid) or sid in seen:
                    raise ValueError("Invalid or duplicate shop ID")
                seen.add(sid)
                groups[group].append(sid)
    return groups


def save_ids(path, groups, report):
    matched = list(groups["matched"])
    for branch in (report, report.get("comparison", {})):
        for row in branch.get("items", []):
            sid = row.get("detail", {}).get("shop_id")
            if sid and not row.get("flags") and sid not in matched:
                matched.append(sid)
    visited = list(groups["visited"])
    for visit in report.get("shop_visits", []):
        sid = visit.get("shop_id")
        if sid and visit.get("status") in ("shop_cards", "empty_shop"):
            visited = [x for x in visited if x != sid] + [sid]
    pending = list(dict.fromkeys(groups["pending"] + report.get("discovered_shop_ids", [])))
    pending = [x for x in pending if x not in matched and x not in visited]
    visited = [x for x in visited if x not in matched]
    data = dict(matched=matched, pending=pending, visited=visited)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf8", dir=path.parent, delete=False) as file:
        json.dump(data, file, indent=2)
    Path(file.name).replace(path)
    report["id_counts"] = {k: len(v) for k, v in data.items()}


def sku_prices(data):
    """Require a named SKU and its own unambiguous yuan price. Never read reviews."""
    found = {}
    for obj in (data, data.get("item") or {}, data.get("skuBase") or {}):
        if not isinstance(obj, dict):
            continue
        for sku in obj.get("skuList") or obj.get("skus") or []:
            if not isinstance(sku, dict):
                continue
            sid = numeric_id(sku.get("skuId"))
            label = sku.get("skuName") or sku.get("name")
            amount = price(sku.get("priceYuan")) or price(sku.get("promotionPriceYuan"))
            if not amount and sku.get("currency") == "CNY":
                amount = price(sku.get("price"))
            if sid and isinstance(label, str) and label.strip() and amount:
                found[sid] = dict(id=sid, title=label, display_cny=amount)
    return list(found.values())


def choose_sku(detail, model, specs):
    candidates = [x for x in detail.get("skus", []) if not reject_title(x["title"], model, specs)]
    if len(candidates) != 1:
        return None
    return candidates[0]


def discover_shops(report, model, maximum, groups=None, shop_pages=1, other=None, specs=(), limit=0, local=()):
    """Follow one public shop hop from listings and up to two seed details."""
    rows = {x["id"]: x for x in report["items"]}
    seeds = {}
    family = product_family(model) if report.get("discovery") or BAND.fullmatch(model) else model
    targets = [model] + ([norm(other)] if other else [])
    def score(row):
        title = norm(row["title"])
        if any(not reject_title(title, m, specs) for m in targets):
            return 0
        if any(m in title for m in targets) and all(v in title for v in specs):
            return 1
        return 2 if any(m in title for m in targets) else 3
    for row in rows.values():
        title = norm(row["title"])
        if family not in title or EXCLUDE.search(title) or re.search("膜|适用|底座|贴|充电|维修|外壳", title):
            continue
        key = row.get("shop_id") or row["id"]
        if key not in seeds or score(row) < score(seeds[key]):
            seeds[key] = row
    groups = groups or read_ids(None)
    known = {sid for ids in groups.values() for sid in ids}
    report["discovered_shop_ids"] = [k for k, row in seeds.items() if row.get("shop_id")]
    def affinity(k):
        return score(seeds[k])
    fresh = sorted((sid for sid in seeds if sid not in known), key=affinity)
    queue = groups["matched"] + groups["pending"] + fresh + groups["visited"]
    if report.get("discovery"):
        queue.sort(key=lambda k: affinity(k) if k in seeds else 2)
    visits = []
    page_supported = True
    report["shop_visits"] = visits
    report["seed_shop_count"] = len(seeds)
    report["initial_ids"] = len(rows)
    visited = set()

    def add(cards, origin):
        added = 0
        for card in cards:
            if card["id"] in rows:
                prior = rows[card["id"]]
                if prior["display_cny"] != card["display_cny"]:
                    prior["listing_price_conflict"] = True
                continue
            rows[card["id"]] = dict(card, discovered_from=origin)
            added += 1
        return added

    # Verify strong candidates before the next store. Never make more
    # requests after a challenge. This cache exists only within this call.
    checked = {target: 0 for target in targets}
    def verify_now(sid):
        if not limit:
            return
        for row in rows.values():
            if row.get("shop_id") != sid or "verified_detail" in row:
                continue
            if not all(norm(word) in norm(row["title"]) for word in local):
                continue
            for target in checked:
                if checked[target] >= limit or reject_title(row["title"], target, specs):
                    continue
                if not row.get("seed_detail"):
                    time.sleep(1)
                detail = row.get("seed_detail") or fetch(row["url"], expected=row["id"])
                row["verified_detail"] = detail
                checked[target] += 1
                if detail["status"] != "detail":
                    report["collection_stop"] = detail["status"]
                    return
                break

    for key in queue:
        if len(visits) >= maximum:
            break
        seed = seeds.get(key)
        sid = seed.get("shop_id") if seed else key
        source = next((k for k, ids in groups.items() if key in ids), "new")
        visit = dict(shop_id=sid, priority=source, via="saved_id" if not seed else "listing")
        if seed:
            visit.update(seed_id=seed["id"], seed_url=seed["url"])
        visits.append(visit)
        if seed and (len(visits) <= 2 or not sid):
            time.sleep(1)
            detail = fetch(seed["url"], expected=seed["id"])
            seed["seed_detail"] = detail
            visit["detail_status"] = detail["status"]
            if detail["status"] not in ("detail", "unavailable", "redirect"):
                report["collection_stop"] = detail["status"]
                break
            if detail["status"] == "detail":
                if sid and detail.get("shop_id") and detail["shop_id"] != sid:
                    visit["status"] = "shop_mismatch"
                    continue
                sid = detail.get("shop_id") or sid
                visit.update(shop_id=sid, via="detail" if detail.get("shop_id") else "listing",
                             link_present=detail.get("shop_link_present", False),
                             related_count=len(detail.get("related", [])),
                             related_new=add(detail.get("related", []), seed["url"]))
        if not sid or sid in visited:
            visit["status"] = "missing_or_duplicate_shop"
            continue
        visited.add(sid)
        time.sleep(1)
        store = fetch(shop_url(sid), shop_id=sid)
        cards = store.pop("items", [])
        visit.update(store, returned=len(cards), new_ids=add(cards, shop_url(sid)))
        if store["status"] not in ("shop_cards", "empty_shop", "shop_unavailable", "redirect", "shop_mismatch"):
            report["collection_stop"] = store["status"]
            break
        verify_now(sid)
        if report.get("collection_stop"):
            break
        if page_supported and store["status"] == "shop_cards" and shop_pages > 1:
            seen_ids = {x["id"] for x in cards}
            visit["next_pages"] = []
            for number in range(2, min(shop_pages, store.get("total_pages") or 1) + 1):
                time.sleep(1)
                url = shop_url(sid, number)
                more = fetch(url, shop_id=sid, page=number)
                batch = more.pop("items", [])
                more.update(requested_page=number, returned=len(batch), new_ids=0)
                visit["next_pages"].append(more)
                if more["status"] != "shop_cards":
                    if more["status"] not in ("redirect", "empty_shop", "shop_unavailable"):
                        report["collection_stop"] = more["status"]
                    break
                if more.get("page_no") != number or not any(x["id"] not in seen_ids for x in batch):
                    more["status"] = "page_not_confirmed"
                    page_supported = False
                    report["shop_paging_stop"] = more["status"]
                    break
                seen_ids.update(x["id"] for x in batch)
                more["new_ids"] = add(batch, url)
                visit["returned"] += len(batch)
                visit["new_ids"] += more["new_ids"]
                verify_now(sid)
                if report.get("collection_stop"):
                    break
            if report.get("collection_stop"):
                break
    report["items"] = list(rows.values())
    report["shop_new_ids"] = sum(v.get("new_ids", 0) for v in visits)
    report["related_new_ids"] = sum(v.get("related_new", 0) for v in visits)
    report["shop_rows"] = sum(v.get("returned", 0) for v in visits)


def search(query, details, terms=(), *, quote_mode=False, model=None, specs=(),
           market="both", base=None, exact=False, all_details=False, expand=False, extras=(), windows=(), pages=1,
           regional=False, no_filters=False, shops=0, also_model=None, groups=None, shop_pages=1, discover=False):
    model, specs = plan(query, model, specs)
    report = (collect(query, model, specs, base, extras, windows, pages, regional, no_filters, discover) if expand
              else fetch(product_url(query), query))
    alt = alternate(query, model, base)
    local = list(terms)
    if not expand and not exact and report["status"] == "redirect" and alt and alt != query:
        first = report
        time.sleep(1)
        report = fetch(product_url(alt), alt)
        report["fallback_from"] = {k: first.get(k) for k in ("query", "http", "status", "url")}
        if not BAND.fullmatch(model):
            local.extend(query.split())
    report["requested_query"] = query
    report["discovery"] = discover
    report["filters"] = dict(model=model, specs=specs)
    if expand and not model:
        local.extend(query.split())
    if shops and report["status"] == "cards" and not report.get("collection_stop"):
        discover_shops(report, model, shops, groups, shop_pages, also_model, specs,
                       20 if all_details else details, local)
    def evaluate(current, target):
        return compare(current, target, specs, local, details, all_details, quote_mode, market, bool(shops))
    if also_model:
        other = dict(status=report["status"], items=[dict(r) for r in report["items"]],
                     filters=dict(model=norm(also_model), specs=specs), discovery=discover)
    result = evaluate(report, model)
    if also_model:
        reason = result.get("collection_stop") or result.get("detail_stop")
        if reason:
            other["collection_stop"] = reason
        result["comparison"] = evaluate(other, norm(also_model))
    return result


def corroborate(report, market):
    """Separate benchmark. Never override the original list/detail mismatch."""
    samples, stores, names = [], set(), set()
    result = dict(status="insufficient_samples", samples=samples, market=market, count=0,
                  basis="three_official_detail_views", listing_disagreement=True)
    report["detail_reference"] = result
    for row in report["items"]:
        if row["flags"] not in ([], ["price_mismatch"]) or row.get("selected_sku"):
            continue
        detail = row["detail"]
        sid = row.get("shop_id")
        name = norm(detail["shop"])
        if not sid or not name or sid in stores or name in names or detail.get("skus"):
            continue
        checks = []
        row["price_checks"] = checks
        for root in SKU_ROOTS:
            url = root + row["url"].split("/")[-1]
            time.sleep(1)
            alt = fetch(url, expected=row["id"], alternate=True)
            checks.append(alt)
            if alt["status"] not in ("detail", "redirect", "unavailable", "id_mismatch"):
                report["detail_stop"] = alt["status"]
                break
            if (alt["status"] != "detail" or alt["id"] != row["id"] or alt.get("shop_id") != sid
                    or alt.get("market") != row["market"] or alt.get("range_price") is not False
                    or alt.get("skus") or alt.get("display_cny") != detail["display_cny"]):
                break
        else:
            samples.append(dict(id=row["id"], shop=detail["shop"], market=row["market"],
                                shop_id=sid, cny=detail["display_cny"],
                                listing_cny=row["display_cny"], url=row["url"]))
            stores.add(sid)
            names.add(name)
        if report.get("detail_stop"):
            break
    result.update(distribution([x["cny"] for x in samples]))
    if len(samples) >= 3:
        result.update(status="reference_only", reference_cny=result["median_cny"],
                      outlier_analysis=outliers(samples))
    result["partial"] = bool(report.get("detail_stop"))


def compare(report, model, specs, local, details, all_details, quote_mode, market, check_skus=False):
    review = []
    if report["status"] == "cards":
        report["unfiltered_count"] = len(report["items"])
        if local:
            report["contains"] = local
        keep, excluded = [], []
        for r in report["items"]:
            reason = reject_title(r["title"], model, specs) if model or specs else None
            if not all(norm(t) in norm(r["title"]) for t in local):
                reason = "contains_mismatch"
            if check_skus and specs and reason in ("ambiguous_model", "spec_mismatch", "variant"):
                title = norm(r["title"])
                if (model in title and not EXCLUDE.search(title)
                        and (not BAND.fullmatch(model) or {x.group() for x in BAND.finditer(title)} == {model})
                        and not re.search("适用|膜|底座|保护|充电", title)):
                    review.append(dict(r, needs_sku=True, original_reason=reason))
            if reason:
                excluded.append(dict(id=r["id"], title=r["title"], reason=reason))
            else:
                keep.append(r)
        report.update(items=keep, excluded=excluded)
        if not keep:
            report["status"] = "no_local_match"
    limit = 20 if all_details else details
    if report.get("collection_stop") not in (None, "source_limit"):
        limit = 0
    if check_skus:
        report["sku_checks"] = []
    verified = [r for r in report["items"] if "verified_detail" in r]
    pending = [r for r in report["items"] if "verified_detail" not in r]
    room = max(0, limit - len(report["items"]))
    for row in verified + pending[:max(0, limit-len(verified))] + review[:min(5, room)]:
        detail = row.pop("verified_detail", None) or row.get("seed_detail")
        if detail is None:
            time.sleep(1)
            detail = fetch(row["url"], expected=row["id"])
        row["detail"] = detail
        if detail["status"] != "detail":
            report["detail_stop"] = detail["status"]
            break
        if row.get("needs_sku"):
            checks, stop = [], None
            if report.get("discovery") and not detail.get("skus"):
                checks, stop = other_sku_pages(row, detail)
            sku = choose_sku(detail, model, specs)
            report["sku_checks"].append(dict(id=row["id"], url=row["url"], title=row["title"],
                                              priced_skus=len(detail.get("skus", [])), selected=sku, alternate_pages=checks))
            if stop:
                report["detail_stop"] = stop
                break
            if not sku:
                continue
            row["selected_sku"] = sku
            report["items"].append(row)
            report["excluded"] = [x for x in report["excluded"] if x["id"] != row["id"]]
            report["status"] = "cards"
        row["market"] = detail["market"]
        a, b = row["display_cny"], detail["display_cny"]
        if a and b and detail["range_price"] is False:
            row["price_match"] = a == b
    for row in report["items"]:
        row["flags"] = price_flags(row)
        if row.get("selected_sku") and row["selected_sku"]["display_cny"] != row["display_cny"]:
            row["flags"].append("sku_price_mismatch")
        if row.get("detail", {}).get("skus") and specs and not row.get("selected_sku"):
            sku = choose_sku(row["detail"], model, specs)
            if not sku or sku["display_cny"] != row["display_cny"]:
                row["flags"].append("sku_unverified")
            else:
                row["selected_sku"] = sku
    report["market_counts"] = {k: sum(r.get("market") == k for r in report["items"])
                               for k in ("taobao", "tmall", "unknown")}
    if quote_mode:
        report["quote"] = summarize(report["items"], model, specs, market)
        if (report.get("discovery") and not report.get("detail_stop") and not report.get("collection_stop")
                and report["quote"]["status"] == "insufficient_samples"
                and any(r["flags"] == ["price_mismatch"] for r in report["items"])):
            corroborate(report, market)
        report["quote"]["partial"] = bool(report.get("collection_stop") or report.get("detail_stop"))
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
    parser.add_argument("--expand", action="store_true", help="Combine official keyword lists and sort orders")
    parser.add_argument("--extra", action="append", default=[], help="Extra search term (up to 5)")
    parser.add_argument("--window", action="append", default=[], help="Price discovery hint LOW-HIGH in CNY (up to 5)")
    parser.add_argument("--pages", type=int, choices=range(1, 6), default=1)
    parser.add_argument("--regional", action="store_true", help="Search official regional pages and both Chinese scripts")
    parser.add_argument("--no-filters", action="store_true", help="Use query-free product paths only")
    parser.add_argument("--shops", type=int, choices=range(1, 25), metavar="1..24", default=None,
                        help="Read public shops linked to the product family (no sort or window)")
    parser.add_argument("--also-model", help="Compare a second Xiaomi Band model with the same spec")
    parser.add_argument("--shop-book", type=Path, help="Local JSON file containing only grouped shop IDs")
    parser.add_argument("--shop-pages", choices=range(1, 9), type=int, default=1)
    parser.add_argument("--discover", action="store_true", help="Find shops with property links from official listings")
    parser.add_argument("--category", help="Separate ID book name for this product category")
    parser.add_argument("--book-dir", type=Path, help="Folder for category books")
    parser.add_argument("--fresh", action="store_true", help="Do not read or write saved shop IDs")
    args = parser.parse_args()
    if args.discover:
        args.shops = args.shops or 6
        args.quote = True
        if args.no_filters or args.regional:
            parser.error("--discover uses official pvids and cannot combine with --no-filters or --regional")
    if args.book_dir and not args.category:
        parser.error("--book-dir requires --category")
    if args.fresh and (args.shop_book or args.category):
        parser.error("--fresh cannot use an ID book")
    if args.category:
        if args.shop_book:
            parser.error("Use --category or --shop-book, not both")
        try:
            args.shop_book = book_for(args.book_dir or Path.home()/"workspace"/"taobao-shops", args.category)
        except ValueError as exc:
            parser.error(str(exc))
    if (args.shop_book or args.shop_pages > 1) and not args.shops:
        parser.error("Use --shops with --shop-book or --shop-pages")
    if args.shop_book and (args.shop_book.is_symlink() or args.shop_book.suffix.lower() != ".json"):
        parser.error("Specify a regular shop ID JSON file")
    try:
        groups = read_ids(args.shop_book)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    if args.shops:
        if not args.query or not plan(args.query, args.model, args.spec)[0]:
            parser.error("--shops requires a query with a model or --model")
        args.no_filters = True
    if args.also_model:
        if not args.shops or not BAND.fullmatch(norm(args.also_model)) or not BAND.fullmatch(plan(args.query, args.model, args.spec)[0]):
            parser.error("--also-model requires --shops and two Xiaomi Band models")
        if args.also_model not in args.extra:
            args.extra.append(args.also_model)
    if args.no_filters and (args.window or args.pages > 1):
        parser.error("--no-filters cannot use --window or pagination")
    if args.regional or args.no_filters:
        args.expand = True
    if len(args.extra) > 5 or len(args.window) > 5:
        parser.error("Use up to 5 extra terms and 5 price windows")
    for w in args.window:
        if not re.fullmatch(r"[0-9]{1,7}-[0-9]{1,7}", w) or int(w.split("-")[0]) >= int(w.split("-")[1]):
            parser.error("Expected a price window such as 200-300")
    if args.extra or args.window or args.pages > 1:
        args.expand = True
    if args.expand and (args.exact or args.detail is not None):
        parser.error("Expanded searches cannot use --exact or --detail")
    if any(not s.strip() or len(s) > 120 for s in [args.model, args.base, *args.extra, *args.spec, *args.contains] if s is not None):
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
                        exact=args.exact, expand=args.expand, extras=args.extra, windows=args.window,
                        pages=args.pages, regional=args.regional, no_filters=args.no_filters, shops=args.shops, also_model=args.also_model,
                        groups=groups, shop_pages=args.shop_pages, discover=args.discover,
                        all_details=args.all_details or (args.quote and not args.details))
    if args.shops:
        result["prior_shop_count"] = sum(map(len, groups.values()))
        result["category"] = args.category
        result["book_enabled"] = bool(args.shop_book)
    if args.shop_book and "shop_visits" in result:
        save_ids(args.shop_book, groups, result)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
