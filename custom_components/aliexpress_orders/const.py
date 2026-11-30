"""Constants for the AliExpress Orders integration."""

from __future__ import annotations

from datetime import timedelta

DOMAIN = "aliexpress_orders"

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
