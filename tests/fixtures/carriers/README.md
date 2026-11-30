# Carrier fixtures

| File | What it is |
|---|---|
| `ukrposhta_1.json` | **Synthetic** (`tools/make_fixtures.py`): S10 parcel `RC000000002EE` still in the transit country (3 events, last `77600`) |
| `ukrposhta_2.json` | **Synthetic**: `RK000000001LV` delivered (7 events: customs, `21700` at the office, `41000` delivered) |
| `novaposhta_1.json` | **Synthetic**: `AENM0000000003`, waybill `20700000000001`, flight `80` → customs → `104` redirect → `7` branch → `8` parcel locker → `9` received |
| `ukrposhta_not_found.json` | Real HTTP 404 body for an invented number |
| `novaposhta_not_found.json` | Real HTTP 404 body for an invented number |
| `meest_empty.xml` | Real Meest answer for an invented number (HTTP 200, empty `result_table`, error code `000`) |
| `meest_1.xml` | **Synthetic**, modelled on the payloads in ha-meest's tests (`tests/payloads.py`, MIT, ha-parcel-integrations): `CV000000001US`, three rows, last `1200` (at the branch) |

Ukrposhta `date` values are local Kyiv time without an offset; Nova Poshta dates are UTC with `Z`.
Field shapes follow the real answers. Real answers for the owner's parcels stay in the git-ignored
`tests/fixtures/private/` (`tools/carrier_dump.py`).
