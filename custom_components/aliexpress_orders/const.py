"""Constants for the AliExpress Orders integration."""

from __future__ import annotations

from datetime import time, timedelta

DOMAIN = "aliexpress_orders"
CONF_COOKIE = "cookie"

# Cookies pushed by the browser extension (push.py)
CONF_PUSH_WEBHOOK_ID = "push_webhook_id"
CONF_PUSH_TOKEN = "push_token"
PUSH_MIN_INTERVAL = timedelta(minutes=1)  # every push makes one AliExpress call
PUSH_MAX_BYTES = 64 * 1024

# AliExpress web API (mtop), as the orders and tracking pages call it
MTOP_BASE = "https://acs.aliexpress.com/h5/{api}/1.0/"
LIST_API = "mtop.aliexpress.trade.buyer.order.list"
LIST_APP_KEY = "24815441"
LIST_REFERER = "https://www.aliexpress.com/p/order/index.html"
TRACK_API = "mtop.ae.ld.querydetail"
TRACK_APP_KEY = "12574478"
TRACK_REFERER = "https://www.aliexpress.com/p/tracking/index.html"
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

# Parcels
VISIBLE_DELIVERED = 14  # days a delivered parcel stays in the card
PURGE_AFTER = 60  # days after delivery (or without any update) a parcel is forgotten

# Schedule and limits (spec: «Обмеження частоти»)
UPDATE_INTERVAL = timedelta(hours=1)
ALI_SYNC_INTERVAL = timedelta(hours=3)
FORCED_SYNC_MIN = timedelta(minutes=10)
ALI_CALL_GAP = 2.0  # seconds between AliExpress calls
MAX_LIST_PAGES = 5
CAPTCHA_PAUSE = timedelta(hours=6)
ALI_TRACKING_RECHECK = timedelta(hours=24)
LIST_LANG = "en_US"  # stable English status texts for order_state()
TRACK_LANG = "uk_UA"  # Ukrainian route texts

# Carriers
CARRIER_CALL_GAP = 1.0  # seconds between carrier calls
PROBE_INTERVAL = timedelta(hours=6)  # asking carriers about a parcel none of them knows yet
QUIET_START = time(0, 0)  # no carrier polling at night (local time)
QUIET_END = time(6, 0)

# Events for automations
EVENT_STATUS_CHANGED = "aliexpress_orders_parcel_status_changed"
EVENT_HANDED_OVER = "aliexpress_orders_parcel_handed_over"
