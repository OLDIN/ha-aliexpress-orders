# /// script
# requires-python = ">=3.11"
# dependencies = ["requests"]
# ///
"""Save redacted AliExpress responses as test fixtures and print the facts the parsers need.

Security:
- cookies are read from a file (the value of the `cookie` header from DevTools) and NEVER printed or saved;
- requests go only to https://acs.aliexpress.com;
- responses are saved only to the git-ignored tests/fixtures/private/ (never committed), after tools/redact.py: ids, tracking numbers, image URLs, titles,
  store names and personal fields are replaced; the output shows only file names and facts.

Run it in your own terminal:
    /opt/homebrew/bin/uv run ~/projects/ha-aliexpress-orders/tools/ali_dump.py ~/ali-cookies.txt
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from redact import Redactor  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "private" / "aliexpress"  # git-ignored
BASE = "https://acs.aliexpress.com/h5/{api}/1.0/"
LIST_API, LIST_KEY = "mtop.aliexpress.trade.buyer.order.list", "24815441"
TRACK_API, TRACK_KEY = "mtop.ae.ld.querydetail", "12574478"
LIST_REF = "https://www.aliexpress.com/p/order/index.html"
TRACK_REF = "https://www.aliexpress.com/p/tracking/index.html"
PAGE2_EXTRA = {"post": "1", "isSec": "1", "needLogin": "true", "ecode": "1"}
UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
MAX_TRACKING = 8


def compact(value) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def load_cookies(path: str) -> dict[str, str]:
    raw = Path(path).expanduser().read_text(encoding="utf-8").strip().strip("\"'")
    if raw.lower().startswith("cookie:"):
        raw = raw.split(":", 1)[1]
    jar: dict[str, str] = {}
    for part in raw.replace("\n", ";").split(";"):
        if "=" in part:
            name, value = part.strip().split("=", 1)
            jar[name.strip()] = value.strip()
    return jar


def cookie_field(jar: dict[str, str], cookie: str, key: str) -> str | None:
    for pair in jar.get(cookie, "").split("&"):
        if pair.startswith(key + "="):
            return pair.split("=", 1)[1]
    return None


def call(jar, api, data, app_key, referer, method="GET", extra=None) -> dict:
    payload = compact(data)
    js: dict = {}
    for _ in range(2):  # the second time with the token the server has just set
        token = jar.get("_m_h5_tk", "").split("_")[0]
        t = str(int(time.time() * 1000))
        params = {
            "jsv": "2.5.1",
            "appKey": app_key,
            "t": t,
            "api": api,
            "v": "1.0",
            "timeout": "15000",
            "type": "originaljson",
            "dataType": "json",
            "sign": hashlib.md5(f"{token}&{t}&{app_key}&{payload}".encode()).hexdigest(),
            **(extra or {}),
        }
        headers = {
            "User-Agent": UA,
            "Referer": referer,
            "Accept": "application/json",
            "Cookie": "; ".join(f"{k}={v}" for k, v in jar.items()),
        }
        if method == "POST":
            r = requests.post(BASE.format(api=api), params=params, data={"data": payload}, headers=headers, timeout=20)
        else:
            r = requests.get(BASE.format(api=api), params={**params, "data": payload}, headers=headers, timeout=20)
        for c in r.cookies:
            jar[c.name] = c.value
        try:
            js = r.json()
        except ValueError:
            return {"ret": [f"HTTP {r.status_code}: not JSON"]}
        ret = " ".join(js.get("ret") or [])
        if not any(x in ret for x in ("TOKEN_EMPTY", "TOKEN_EXOIRED", "TOKEN_EXPIRED")):
            return js
    return js


def ok(js: dict) -> bool:
    return any(x.startswith("SUCCESS") for x in js.get("ret") or [])


def why(js: dict) -> str:
    code = " ".join(js.get("ret") or []).split("::")[0]
    if "SESSION_EXPIRED" in code or "LOGIN" in code.upper():
        return f"{code} → the session is gone: copy the cookies again"
    if "RGV587" in code or "USER_VALIDATE" in code:
        return f"{code} → AliExpress asks for a captcha"
    return code


def blocks(data: dict) -> dict:
    return data.get("data") or {}


def orders_of(data: dict) -> list[dict]:
    return [b["fields"] for k, b in blocks(data).items() if k.startswith("pc_om_list_order_") and "fields" in b]


def block_name(data: dict, tag: str) -> str | None:
    return next((k for k, b in blocks(data).items() if isinstance(b, dict) and b.get("tag") == tag), None)


def page2_request(data: dict, region: str, lang: str) -> dict | None:
    """The «more orders» request, built from the first page as the orders page does it."""
    body, header = block_name(data, "pc_om_list_body"), block_name(data, "pc_om_list_header_action")
    if not body or not header:
        return None
    request_blocks = {body: json.loads(compact(blocks(data)[body])), header: json.loads(compact(blocks(data)[header]))}
    request_blocks[body].setdefault("fields", {})["pageIndex"] = 2
    params = {
        "data": compact(request_blocks),
        "linkage": compact(data.get("linkage")),
        "hierarchy": compact(data.get("hierarchy")),
        "endpoint": compact(data.get("endpoint")),
        "operator": body,
    }
    return {"params": compact(params), "shipToCountry": region, "_lang": lang}


def status_of(order: dict) -> str:
    return f"{((order.get('utParams') or {}).get('args') or {}).get('orderStatus')} = {order.get('statusText')}"


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    jar = load_cookies(sys.argv[1])
    region = cookie_field(jar, "aep_usuc_f", "region") or "UA"
    lang = cookie_field(jar, "aep_usuc_f", "b_locale") or "en_US"
    tz = time.strftime("%z")
    OUT.mkdir(parents=True, exist_ok=True)
    redactor = Redactor()

    def save(name: str, data: dict) -> None:
        (OUT / name).write_text(
            json.dumps(redactor.redact(data), ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
        )
        print("saved", name)

    init = call(
        jar,
        LIST_API,
        {
            "statusTab": None,
            "renderType": "init",
            "clientPlatform": "pc",
            "shipToCountry": region,
            "_lang": lang,
            "timeZone": f"GMT{tz}",
        },
        LIST_KEY,
        LIST_REF,
    )
    if not ok(init):
        sys.exit(f"order list: {why(init)}")
    page1 = init["data"]
    save("order_list_init.json", page1)
    body1 = blocks(page1)[block_name(page1, "pc_om_list_body")]["fields"]
    orders = orders_of(page1)
    print(f"\nFACT page 1: {len(orders)} orders, hasMore={body1.get('hasMore')}, pageSize={body1.get('pageSize')}")

    if body1.get("hasMore"):
        time.sleep(2)
        request = page2_request(page1, region, lang)
        more = call(jar, LIST_API, request, LIST_KEY, LIST_REF, method="POST", extra=PAGE2_EXTRA) if request else {}
        if ok(more):
            page2 = more["data"]
            save("order_list_page2.json", page2)
            body2_name = block_name(page2, "pc_om_list_body")
            body2 = blocks(page2)[body2_name]["fields"] if body2_name else {}
            new = [o for o in orders_of(page2) if o.get("orderId") not in {x.get("orderId") for x in orders}]
            print(
                f"FACT 1 page 2 (POST, extra {sorted(PAGE2_EXTRA)}): {len(orders_of(page2))} orders, "
                f"{len(new)} new, pageIndex={body2.get('pageIndex')}, hasMore={body2.get('hasMore')}, "
                f"top keys={sorted(page2)}"
            )
            orders += new
        else:
            print(f"FACT 1 page 2 FAILED: {why(more) if more else 'no body/header block'}")

    print("FACT 2 orderStatus = statusText:", sorted({status_of(o) for o in orders}))
    suffixes = {str(o.get("orderId"))[-4:] for o in orders}
    print("FACT 6 last 4 digits of every orderId are the same:", len(suffixes) == 1)

    # Tracking: one order of every status first, then the rest, newest first
    chosen, seen_status = [], set()
    for order in orders:
        if status_of(order) not in seen_status:
            seen_status.add(status_of(order))
            chosen.append(order)
    chosen += [o for o in orders if o not in chosen]
    tz_track = f"GMT{tz[:3]}:{tz[3:]}"
    lines_per_order, mail_numbers, item_keys, eta_info = [], [], set(), {}
    first_with_events = None
    for i, order in enumerate(chosen[:MAX_TRACKING], start=1):
        time.sleep(1.5)
        data = {
            "tradeOrderId": str(order["orderId"]),
            "tradeOrderLineId": "",
            "terminalType": "PC",
            "needPageDisplayInfo": True,
            "timeZone": tz_track,
            "_lang": lang,
            "_currency": "USD",
        }
        tracking = call(jar, TRACK_API, data, TRACK_KEY, TRACK_REF)
        if not ok(tracking):
            print(f"tracking {i}: {why(tracking)}")
            continue
        save(f"tracking_{i}.json", tracking["data"])
        lines = ((tracking["data"].get("module") or {}).get("trackingDetailLineList")) or []
        lines_per_order.append(len(lines))
        for line in lines:
            mail_numbers.append(line.get("mailNo"))
            for item in line.get("packageItemList") or []:
                item_keys.update(item)
            if isinstance(line.get("etaInfo"), dict):
                eta_info.update({k: type(v).__name__ for k, v in line["etaInfo"].items()})
            if first_with_events is None and line.get("detailList"):
                first_with_events = data
    print("FACT 3 packageItemList keys:", sorted(item_keys))
    print("FACT 4 etaInfo keys and types:", eta_info)
    print("FACT tracking lines per order:", lines_per_order)
    numbers = [n for n in mail_numbers if n]
    print("FACT parcels shared by several orders:", len(numbers) - len(set(numbers)))

    if first_with_events:
        time.sleep(1.5)
        uk = call(jar, TRACK_API, {**first_with_events, "_lang": "uk_UA"}, TRACK_KEY, TRACK_REF)
        if ok(uk):
            save("tracking_uk.json", uk["data"])
            texts = [
                d.get("trackingDetailDesc") or ""
                for line in uk["data"]["module"]["trackingDetailLineList"]
                for d in line.get("detailList") or []
            ]
            print("FACT 5 _lang=uk_UA gives Ukrainian texts:", any(re.search("[А-Яа-яІіЇїЄєҐґ]", t) for t in texts))
        else:
            print("FACT 5 uk_UA tracking:", why(uk))
    print("\nDone. Nothing above contains cookies; the saved files are redacted.")


if __name__ == "__main__":
    main()
