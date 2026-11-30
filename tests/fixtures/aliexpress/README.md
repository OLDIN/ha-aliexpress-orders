# AliExpress fixtures (synthetic)

Written by `tools/make_fixtures.py`. Every value is invented; only the shape follows the real answers
(see `docs/aliexpress-api.md`). Real dumps of an account never go here: `tools/ali_dump.py` writes them to the
git-ignored `tests/fixtures/private/`.

| File | Content |
|---|---|
| `order_list_init.json` | Page 1: orders `8000000000000001` (Awaiting delivery, «Паяльник T12»), `…02` («Кабель USB-C» ×2), `…03` («Чохол»), `…04` («Лампа»), all Completed except the first; `hasMore: true` |
| `order_list_page2.json` | Page 2: `…05` (status 7 «Awaiting shipment», an invented code: the text decides), `…06` (Completed); `hasMore: false` |
| `tracking_8000000000000001.json` | `RC000000002EE`, still abroad, no local carrier yet, one event without a code |
| `tracking_uk.json` | The same parcel with Ukrainian texts (`_lang: uk_UA`) |
| `tracking_8000000000000002.json`, `…03.json` | One parcel `RK000000001LV` for two orders (Ukrposhta, delivered) |
| `tracking_8000000000000004.json` | `AENM0000000003` (Nova Poshta, delivered) |
| `tracking_8000000000000005.json` | No tracking lines yet (not shipped) |
