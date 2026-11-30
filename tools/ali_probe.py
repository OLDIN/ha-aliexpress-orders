# /// script
# requires-python = ">=3.11"
# dependencies = ["requests"]
# ///
"""Проба AliExpress: список замовлень і трекінг через веб-API mtop.

Безпека:
- cookies читаються з файлу (значення заголовка `cookie` з DevTools) і НІДЕ не виводяться;
- запити йдуть лише на https://acs.aliexpress.com;
- друкується тільки: замовлення, статус, перевізник, трек-номер, останні події.

Запуск (у своєму терміналі):
    /opt/homebrew/bin/uv run ~/projects/ha-aliexpress-orders/tools/ali_probe.py ~/ali-cookies.txt
    ... --structure   # додатково: структура відповіді списку (лише ключі, без значень)
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
from datetime import datetime

import requests

BASE = "https://acs.aliexpress.com/h5/{api}/1.0/"
LIST_API = "mtop.aliexpress.trade.buyer.order.list"
TRACK_API = "mtop.ae.ld.querydetail"
# appKey з HAR: сторінка замовлень (order.count) і сторінка трекінгу (querydetail)
LIST_APP_KEYS = ["24815441", "12574478"]
TRACK_APP_KEY = "12574478"
UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
MAX_ORDERS = 15


def load_cookies(path: str) -> dict[str, str]:
    raw = open(path, encoding="utf-8").read().strip()
    if raw.lower().startswith("cookie:"):
        raw = raw.split(":", 1)[1]
    jar: dict[str, str] = {}
    for part in raw.split(";"):
        if "=" in part:
            k, v = part.strip().split("=", 1)
            jar[k] = v
    return jar


def cookie_field(jar: dict[str, str], cookie: str, key: str) -> str | None:
    """Поле з cookie виду `a=1&b=2` (як getCookie('aep_usuc_f', 'region') на сторінці)."""
    for pair in jar.get(cookie, "").split("&"):
        if pair.startswith(key + "="):
            return pair.split("=", 1)[1]
    return None


def call(jar: dict[str, str], api: str, data: dict, app_key: str, referer: str) -> dict:
    payload = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
    for _ in range(2):  # другий раз — якщо сервер видав новий _m_h5_tk
        token = jar.get("_m_h5_tk", "").split("_")[0]
        t = str(int(time.time() * 1000))
        sign = hashlib.md5(f"{token}&{t}&{app_key}&{payload}".encode()).hexdigest()
        params = {
            "jsv": "2.5.1",
            "appKey": app_key,
            "t": t,
            "sign": sign,
            "api": api,
            "v": "1.0",
            "timeout": "15000",
            "type": "originaljson",
            "dataType": "json",
            "data": payload,
        }
        headers = {
            "User-Agent": UA,
            "Referer": referer,
            "Accept": "application/json",
            "Cookie": "; ".join(f"{k}={v}" for k, v in jar.items()),
        }
        r = requests.get(BASE.format(api=api), params=params, headers=headers, timeout=20)
        for c in r.cookies:  # сервер оновлює токен через Set-Cookie
            jar[c.name] = c.value
        try:
            js = r.json()
        except ValueError:
            return {"ret": [f"HTTP {r.status_code}: не JSON"]}
        ret = " ".join(js.get("ret") or [])
        if "TOKEN_EMPTY" in ret or "TOKEN_EXOIRED" in ret or "TOKEN_EXPIRED" in ret:
            continue
        return js
    return js


def ret_ok(js: dict) -> bool:
    return any(x.startswith("SUCCESS") for x in js.get("ret") or [])


def explain(js: dict) -> str:
    ret = " ".join(js.get("ret") or [])
    if "SESSION_EXPIRED" in ret or "LOGIN" in ret.upper():
        return f"{ret} → сесія недійсна, скопіюй cookies заново"
    if "USER_VALIDATE" in ret or "RGV587" in ret:
        return f"{ret} → AliExpress просить капчу (антибот)"
    return ret


def walk_orders(node, found: dict) -> None:
    """Збирає словники з полем orderId, бо точної структури ultron-дерева ще не знаємо."""
    if isinstance(node, dict):
        oid = node.get("orderId")
        if isinstance(oid, (str, int)) and str(oid).isdigit() and len(str(oid)) >= 10:
            rec = found.setdefault(str(oid), {})
            for k, v in node.items():
                if isinstance(v, (str, int)) and ("status" in k.lower() or "title" in k.lower() or "name" in k.lower()):
                    rec.setdefault(k, v)
        for v in node.values():
            walk_orders(v, found)
    elif isinstance(node, list):
        for v in node:
            walk_orders(v, found)


def structure(node, path="", depth=0, out=None, seen=None):
    """Шляхи ключів без значень — безпечно показувати."""
    out = [] if out is None else out
    seen = set() if seen is None else seen
    if depth > 6:
        return out
    if isinstance(node, dict):
        for k, v in node.items():
            key = k if not any(ch.isdigit() for ch in k[-6:]) else k.rstrip("0123456789") + "<N>"
            p = f"{path}.{key}"
            if p not in seen:
                seen.add(p)
                out.append(f"{p} ({type(v).__name__})")
            structure(v, p, depth + 1, out, seen)
    elif isinstance(node, list) and node:
        structure(node[0], path + "[]", depth + 1, out, seen)
    return out


def ts(ms) -> str:
    try:
        return datetime.fromtimestamp(int(ms) / 1000).strftime("%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        return "?"


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    jar = load_cookies(sys.argv[1])
    if "_m_h5_tk" not in jar:
        print("⚠️  У cookies немає _m_h5_tk — спробую отримати його першим запитом.")
    region = cookie_field(jar, "aep_usuc_f", "region") or "UA"
    lang = cookie_field(jar, "aep_usuc_f", "b_locale") or "en_US"
    tz = time.strftime("%z")  # +0200
    list_data = {
        "statusTab": None,
        "renderType": "init",
        "clientPlatform": "pc",
        "shipToCountry": "US" if region == "CN" else region,
        "_lang": lang,
        "timeZone": f"GMT{tz}",
    }

    js = {}
    for key in LIST_APP_KEYS:
        js = call(jar, LIST_API, list_data, key, "https://www.aliexpress.com/p/order/index.html")
        if ret_ok(js):
            break
        print(f"список з appKey {key}: {explain(js)}")
    if not ret_ok(js):
        sys.exit("Список замовлень не отримано.")

    if "--structure" in sys.argv:
        print("\n".join(structure(js.get("data"), "data")[:400]))
        print()

    orders: dict[str, dict] = {}
    walk_orders(js.get("data"), orders)
    print(f"Знайдено замовлень на першій сторінці: {len(orders)}\n")

    tz_track = f"GMT{tz[:3]}:{tz[3:]}"
    for oid, info in list(orders.items())[:MAX_ORDERS]:
        title = next((str(v) for k, v in info.items() if "title" in k.lower() or "name" in k.lower()), "")
        status = next((str(v) for k, v in info.items() if "status" in k.lower()), "")
        print(f"Замовлення …{oid[-4:]} | {status} | {title[:60]}")
        tj = call(
            jar,
            TRACK_API,
            {
                "tradeOrderId": oid,
                "tradeOrderLineId": "",
                "terminalType": "PC",
                "needPageDisplayInfo": True,
                "timeZone": tz_track,
                "_lang": "en_UA",
                "_currency": "USD",
            },
            TRACK_APP_KEY,
            "https://www.aliexpress.com/p/tracking/index.html",
        )
        if not ret_ok(tj):
            print(f"   трекінг: {explain(tj)}")
        else:
            lines = ((tj.get("data") or {}).get("module") or {}).get("trackingDetailLineList") or []
            if not lines:
                print("   трекінгу ще немає")
            for line in lines:
                print(
                    f"   перевізник: {line.get('logisticsCarrierName')} | трек: {line.get('mailNo')}"
                    f" | первинний: {line.get('originMailNo')}"
                )
                for ev in (line.get("detailList") or [])[:3]:
                    print(
                        f"     {ts(ev.get('time'))} {ev.get('trackingPrimaryCode')} — "
                        f"{(ev.get('trackingDetailDesc') or '')[:80]}"
                    )
        print()
        time.sleep(1.5)


if __name__ == "__main__":
    main()
