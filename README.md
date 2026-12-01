# AliExpress Orders for Home Assistant

<img src="custom_components/aliexpress_orders/brand/icon.png" alt="" width="96" align="right">

Your AliExpress orders show up in Home Assistant by themselves, as parcels: no tracking numbers to type.
The integration finds out which Ukrainian carrier has each parcel (Ukrposhta, Nova Poshta or Meest), follows it
there, shows everything in one dashboard card «Посилки» and can push the key moments to your phone.

![The Parcels card](tests/js/__snapshots__/list.png)

*(The picture uses invented parcels.)*

## What it does

- Reads your orders and their tracking from your AliExpress account, every 3 hours.
- Turns them into **parcels**: orders that travel together under one tracking number become one parcel; an order
  split into several packages becomes several parcels; orders not shipped yet are shown as «awaiting shipment».
- Finds the **Ukrainian carrier**: first the one AliExpress names, then by the number's format (S10 numbers like
  `RK…LV` → Ukrposhta, `AENM…` → Nova Poshta), confirmed by the carrier's public tracking. Carriers are polled hourly,
  not at night (00:00–06:00).
- One timeline per parcel: AliExpress events and the carrier's events together, in Ukrainian.
- Shows only exact data: an arrival date only when AliExpress or Nova Poshta gives one, no estimated percentages.

## Installation

1. HACS → three dots → **Custom repositories** → add `https://github.com/OLDIN/ha-aliexpress-orders` (Integration).
2. Install **AliExpress Orders** and restart Home Assistant.
3. **Settings → Devices & services → Add integration → AliExpress Orders**.

## Setup: the cookie header

AliExpress has no API for buyers, and its login page is protected by an anti-bot check and e-mail codes, so the
integration cannot log in with a password. Instead it uses the session of your browser:

1. Open [aliexpress.com](https://www.aliexpress.com/p/order/index.html) and log in.
2. Open the developer tools (F12) → **Network**, reload the page, click any request to `aliexpress.com`.
3. In **Request Headers** copy the whole value of `cookie`.
4. Paste it into the integration's form.

The cookies stay in Home Assistant only (in its config entry storage). They are never logged and are removed from
diagnostics. The integration keeps the cookies AliExpress refreshes, so the session lives as long as it is used.
When the session ends, Home Assistant asks you to re-authenticate the integration and paste fresh cookies (and,
with Notify Subscriptions, sends a push). Several AliExpress accounts can be added; the card shows the parcels of all of them.

## The card

The integration adds `custom:aliexpress-orders-card` to the dashboard resources by itself (storage-mode dashboards):

```yaml
type: custom:aliexpress-orders-card
title: Посилки   # optional
```

Sections: waiting for pickup → in transit → awaiting shipment → received in the last 14 days (folded). Every row shows
the latest event of the route, its place and time, the carrier, the tracking number (tap to copy) and a 4-step bar:
AliExpress → carrier → pickup point → received. Tap a row for the whole route and links to the orders.
Ukrainian or English, following Home Assistant's language; light and dark themes.

YAML-mode dashboards: add the resource by hand — `/aliexpress_orders_static/aliexpress-orders-card.js` (JavaScript module).

## Entities, events and actions

| Entity | State |
|---|---|
| `sensor.aliexpress_orders_in_transit` | parcels on the way (including problems and returns) |
| `sensor.aliexpress_orders_awaiting_pickup` | parcels waiting at a pickup point; attribute `parcels`: title, carrier, location, since |
| `sensor.aliexpress_orders_awaiting_shipment` | orders AliExpress has not shipped yet |
| `sensor.aliexpress_orders_last_sync` | the last successful AliExpress sync (diagnostic) |

| Event | Data |
|---|---|
| `aliexpress_orders_parcel_status_changed` | `parcel_id`, `old_status`, `new_status`, `carrier`, `title` |
| `aliexpress_orders_parcel_handed_over` | `parcel_id`, `carrier`, `carrier_ref`, `title` (a Ukrainian carrier has the parcel) |

Statuses: `awaiting_shipment`, `in_transit`, `at_pickup_point`, `delivered`, `returning`, `problem`, `unknown`.
The first sync after setup is silent: no events and no pushes for parcels that already existed.

Action `aliexpress_orders.refresh` polls the carriers now, and AliExpress too unless it was asked less than
10 minutes ago.

## Pushes

With [Notify Subscriptions](https://github.com/OLDIN/ha_notify_subscriptions) installed, the integration creates the
topic **«Посилки»** (`parcels`), **off by default**, and sends to it:

- 📦 the parcel is now at Ukrposhta / Nova Poshta / Meest (for Ukrposhta with a reminder that it can be redirected to
  a parcel locker in the Ukrposhta app);
- 📬 it is waiting for pickup, with the place;
- ⚠️ there is a problem with it;
- the AliExpress session has ended.

Subscribe to the topic in the Notify Subscriptions card. Each moment is pushed once per parcel. The topic is created
once and never changed again, so the access you set on it stays.

## Limits

- The AliExpress part uses the same web API as the AliExpress pages, not an official API; it may change.
- How long an AliExpress session lives is not known yet.
- If AliExpress asks for a captcha, requests to AliExpress pause for 6 hours (a repair issue tells you); carriers keep
  being tracked.
- Meest is best effort: no real AliExpress parcel has gone through Meest yet.
- Redirecting a parcel to a parcel locker is not automated (Ukrposhta allows it only in its app).

## Privacy

Requests go only to AliExpress and the carriers' public tracking. Diagnostics contain no cookies, tracking numbers,
order ids, items or places. The test data in this repository is invented (`tools/make_fixtures.py`); real answers
dumped with `tools/ali_dump.py` / `tools/carrier_dump.py` stay in the git-ignored `tests/fixtures/private/`, and a
pre-commit hook rejects cookie values and real tracking numbers listed in the git-ignored `.hygiene-deny`.

## Development

```bash
scripts/setup_dev_env.sh            # once: .venv-ha with Home Assistant + test dependencies (Python 3.13)
npm ci                              # once: card test dependencies (vitest, puppeteer + Chromium)
.venv-ha/bin/pytest                 # tests against a real Home Assistant core
npm test                            # card tests + image snapshots (tests/js/__snapshots__)
scripts/check.sh                    # everything CI runs: pre-commit, mypy, pytest, card tests, hassfest
```

`pre-commit install` adds the hooks: ruff, whitespace and the hygiene check before each commit, `scripts/check.sh push`
before each push. Design and plan: `docs/superpowers/`; the AliExpress API notes: `docs/aliexpress-api.md`;
the card design: `docs/card-design.md`. Releases: [docs/VERSION_MANAGEMENT.md](docs/VERSION_MANAGEMENT.md).

## Credits

Carrier status tables and the Meest tracking check are adapted from
[ha-ukrposhta](https://github.com/ha-parcel-integrations/ha-ukrposhta),
[ha-nova-post](https://github.com/ha-parcel-integrations/ha-nova-post) and
[ha-meest](https://github.com/ha-parcel-integrations/ha-meest) (MIT, see `NOTICE`). The order-list paging follows
[TiberioG/AliExpress-Order-Export](https://github.com/TiberioG/AliExpress-Order-Export) (MIT).

## License

MIT
