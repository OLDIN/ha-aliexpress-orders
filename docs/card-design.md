# Card «Посилки»: chosen design (A3)

Chosen by the owner on 2026-12-01 from variants A, A2, A3, B and C (drawn mockups in the owner's notes).
The picture uses invented data.

![A3](card-design-a3.png)

## Layout

- **Header:** the card title (`title` option, default «Посилки» / "Parcels") and, on the right, «оновлено HH:MM»
  (the latest AliExpress sync of all accounts) with a refresh button that calls `aliexpress_orders.refresh`.
- **Warning line** under the header for an account whose state is `auth_failed`
  («Сесія AliExpress закінчилась — встав cookies заново») or `captcha` («AliExpress просить капчу — відкрий сайт у браузері»).
- **Sections**, in this order, each with a count, shown only when not empty:
  1. «Чекають у пункті видачі» — `at_pickup_point`;
  2. «В дорозі» — `in_transit`, `problem`, `returning`, `unknown`;
  3. «Очікують відправки» — `awaiting_shipment`;
  4. «Отримані за 14 днів» — `delivered`, collapsed until its header is tapped.
- **A parcel row:**
  - photo of the first item (two items: two stacked photos; no photo: a package icon);
  - line 1: parcel title and the carrier chip (AliExpress / Укрпошта / Нова пошта / Meest);
  - line 2: the **latest event of the route** (`status_text`), green when the parcel can be picked up, red for
    `problem` / `returning`; then «· прибуде DD.MM» when the carrier or AliExpress gave an ETA (never computed);
  - line 3: the place and time of that event («Київ 1 · 29.11 14:05»; AliExpress events have no place), and the
    tracking number on the right with a copy button;
  - a 4-segment stage bar: AliExpress → carrier → pickup point → received, filled by the real status
    (awaiting shipment 0, still with AliExpress 1, with a Ukrainian carrier 2, at the pickup point 3, delivered 4);
  - a green stripe on the left when it can be picked up, a red one for a problem.
- **Tapping a row** opens its route under it, newest first: time, source (AliExpress or the carrier) and text;
  the four newest events, then «ще N подій» to show the rest; below them the items with links to their orders.
- Times are shown in Home Assistant's time zone as `DD.MM HH:MM`. Texts in Ukrainian or English by HA's language.
- Colours come from HA theme variables, so the card follows the light and dark themes.
