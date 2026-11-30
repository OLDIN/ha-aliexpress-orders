# AliExpress Orders Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (inline, no subagents, TDD) to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Home Assistant custom integration `aliexpress_orders` that pulls the owner's AliExpress orders from the account (session cookies pasted in the HA UI), turns them into parcels keyed by tracking number, finds the Ukrainian carrier (Ukrposhta / Nova Poshta / Meest) on its own, tracks the parcel there, pushes the key moments through ha-notify-subscriptions and shows everything in one dashboard card «Посилки».

**Architecture:** One integration, one `DataUpdateCoordinator` per AliExpress account (config entry). An async mtop client talks to AliExpress, parsers turn responses into frozen models, small carrier trackers behind one `CarrierTracker` protocol return `CarrierResult`s, and a pure `merge` module owns every status rule. State (parcels, history, carrier cache, push dedupe) lives in an HA `Store`. The card gets data over a WebSocket subscription, not through entity attributes.

**Tech Stack:** Python 3.13, Home Assistant (pinned by `pytest-homeassistant-custom-component==0.13.316`, HA 2026.2.3), aiohttp from HA, `xml.etree` for Meest; vanilla JS web component for the card; pytest + `aioclient_mock`, vitest + puppeteer image snapshots; ruff, mypy, hassfest, pre-commit; GitHub Actions; HACS custom repository.

**Spec:** `docs/superpowers/specs/2026-11-30-aliexpress-orders-design.md` (approved 2026-11-30). Research and live findings: vault note `projects/homelab/homeassistant/ha-parcels.md`.

## Global Constraints

- Domain `aliexpress_orders`, name "AliExpress Orders", public repo `OLDIN/ha-aliexpress-orders`, local dir `~/projects/ha-aliexpress-orders`, installed as a HACS custom repository.
- Tooling, layout and conventions copy `~/projects/ha-notify-subscriptions`: `.ruff.toml` (line length 120, py313), `pytest.ini` (asyncio auto, `pythonpath = custom_components .`), `requirements.txt`, `scripts/setup_dev_env.sh`, `scripts/check.sh`, `scripts/bump_version.py`, `.pre-commit-config.yaml` (pre-commit + pre-push), `package.json` / `vitest.config.js`, `.github/workflows/ci.yml` + `release.yml`, `frontend.py` resource registration. No extra Python requirements in `manifest.json`.
- **Secrets.** Claude never reads cookie files or cookie values. Cookies live only in the config entry (`entry.data["cookie"]`). No log line, exception message, diagnostics dump, fixture, doc or commit contains a cookie value or request headers. Scripts that need cookies are run by the owner in their own terminal (not via `!`); Claude sees only their output.
- **Personal data.** Real tracking numbers, order ids, product/sku ids, image URLs, store names and item titles never enter the repo. Examples use only `RK000000001LV`, `RC000000002EE`, `AENM0000000003`, TTN `20700000000001`, order id `8000000000000001`. Real numbers go into the gitignored `.hygiene-deny` file, which the hygiene hook enforces.
- **AliExpress load limits.** Account sync at most every 3 h; forced refresh at most every 10 min; ≥ 2 s between AliExpress calls; at most 5 order-list pages per sync; captcha (`RGV587` / `USER_VALIDATE`) → no AliExpress calls for 6 h.
- **Carrier load limits.** Carriers polled hourly, never 00:00–06:00 local time; a parcel without a carrier is probed at most once per 6 h, except right after AliExpress reports `AE_CC_HO_OUT_SUCCESS` or `AE_LH_POST_COLLECTION`.
- **Exact data only.** `eta` comes only from AliExpress `etaInfo` or Nova Poshta `scheduled_delivery_date`; no percentages, no computed dates.
- **First sync is silent:** no events and no pushes until the store has been initialized once.
- **Retention:** delivered parcels are visible for 14 days; parcels delivered more than 60 days ago, or not updated for 60 days, are purged.
- **Borrowed tables:** status tables come from ha-ukrposhta, ha-nova-post and ha-meest (MIT); each copied module starts with an attribution comment, and `NOTICE` lists the three projects. Own fixes: Ukrposhta `31300` → `in_transit`, Ukrposhta `lang=uk`, Nova Poshta `Accept-Language: uk`.
- User-facing copy in pushes is Ukrainian (exact strings in Task 13); config flow, entity names and the card have `en` and `uk`.
- Commits: conventional English messages, **no assistant attribution** (no `Co-Authored-By`, no "Generated with"). Push to `main` only through PRs once CI exists (Task 1 does the first push directly).
- After each task: tick its boxes here; when a vault TODO line in `ha-parcels.md` is satisfied, tick it there too.
- Test command: `.venv-ha/bin/pytest -q`; full local CI: `scripts/check.sh`.

## Review Focus

1. **Cookie pasted in odd shapes:** with a `cookie:` prefix, wrapped in quotes, with newlines, or with a trailing `;`. The flow should accept it as-is. Test in Task 3 (`test_parse_cookie_header_shapes`).
2. **A carrier tracker timeout or 5xx is not «not found».** It must not clear the carrier, change status or count as a probe. Tests in Task 5 (`test_server_error_raises`) and Task 10 (`test_carrier_error_keeps_parcel`).
3. **HA restarts between polls.** History, carrier and already-sent pushes survive; no duplicate push after a restart. Test in Task 10 (`test_restart_keeps_state_and_dedupe`).
4. **One order split into two parcels, and two orders consolidated into one parcel, at the same time.** Items are neither lost nor duplicated. Test in Task 8 (`test_split_and_consolidation`).
5. **AliExpress session expires while parcels are with carriers.** Carriers keep updating, reauth starts once and the push is sent once. Test in Task 9 (`test_auth_failure_keeps_carriers_and_notifies_once`).

---

### Task 1: Repository bootstrap and hygiene hook

**Files:**
- Move: `~/projects/ha-parcels` → `~/projects/ha-aliexpress-orders` (keeps `tools/ali_probe.py`, `docs/`, `.gitignore`)
- Create: copies of the tooling files listed in Global Constraints, with `notify_subscriptions` → `aliexpress_orders`. `package.json` name is `ha-aliexpress-orders`, and its description mentions the card.
- Create: `custom_components/aliexpress_orders/{__init__.py,manifest.json,const.py,strings.json,translations/en.json,translations/uk.json}`, `hacs.json`, `LICENSE` (MIT, OLDIN), `NOTICE`
- Create: `tools/hygiene_check.py`, `tests/tools/test_hygiene.py`, `tests/conftest.py`
- Modify: `.gitignore`: add `.hygiene-deny`, `.venv-ha/`, `node_modules/`, `.hassfest-core/`, `tests/js/__snapshots__/*-diff.png`. Keep the existing `*cookies*`, `*.har`, `captures/`, `__pycache__/`.
- Modify: `.pre-commit-config.yaml`: add a local hook `hygiene` (`entry: python3 tools/hygiene_check.py`, `language: system`, files passed)

**Interfaces:**
- Produces: `tools/hygiene_check.check_files(paths: list[Path], deny: set[str]) -> list[tuple[Path, int, str]]` (file, 1-based line, what matched); `main(argv: list[str]) -> int` reads `.hygiene-deny` (one value per line, `#` comments) and returns 1 on any finding.
- Produces: `const.py` with `DOMAIN = "aliexpress_orders"`.
- Produces: `manifest.json`:

```json
{"domain": "aliexpress_orders", "name": "AliExpress Orders", "after_dependencies": ["frontend", "lovelace"],
 "codeowners": ["@OLDIN"], "config_flow": true, "dependencies": ["http", "websocket_api"],
 "documentation": "https://github.com/OLDIN/ha-aliexpress-orders", "integration_type": "service",
 "iot_class": "cloud_polling", "issue_tracker": "https://github.com/OLDIN/ha-aliexpress-orders/issues",
 "requirements": [], "version": "0.1.0"}
```

- [x] **Step 1: Move the folder, `git init -b main`, and copy the tooling.** Run `scripts/setup_dev_env.sh` and `npm ci` (the card tests are added in Task 16; vitest runs with `--passWithNoTests` until then).
- [x] **Step 2: Write the failing hygiene tests**

```python
def test_flags_cookie_value(tmp_path):
    f = tmp_path / "a.txt"
    f.write_text("x\ncookie: _m_h5_tk=0123456789abcdef_1700000000000; a=b\n")  # hygiene: allow
    assert check_files([f], set()) == [(f, 2, "_m_h5_tk")]


def test_ignores_code_and_docs_mentions(tmp_path):
    f = tmp_path / "a.py"
    f.write_text('jar.get("_m_h5_tk")\n# (`_m_h5_tk=`, `cookie2=`)\n')
    assert check_files([f], set()) == []


def test_flags_denied_value(tmp_path):
    f = tmp_path / "b.json"
    f.write_text('{"mailNo": "RK999999999LV"}')
    assert check_files([f], {"RK999999999LV"}) == [(f, 1, "RK999999999LV")]


def test_fake_examples_pass(tmp_path):
    f = tmp_path / "c.md"
    f.write_text("RK000000001LV AENM0000000003 20700000000001")
    assert check_files([f], set()) == []
```

- [x] **Step 3: Run:** `.venv-ha/bin/pytest tests/tools/test_hygiene.py -q`. Expected: FAIL (module missing).
- [x] **Step 4: Implement `check_files`.** A cookie value is one of the names `_m_h5_tk, _m_h5_tk_enc, cookie2, x5sec, xman_t, xman_f, xman_us_t, xman_us_f, aep_usuc_f, _tb_token_, sgcookie, intl_common_forever, havana_lgc2_<digits>, ali_apache_id, acs_usuc_t`, followed by `=` and at least 8 characters of `[A-Za-z0-9%_.|-]`. Denied values match as plain substrings.
- [x] **Step 5: Add the integration skeleton:** `__init__.py` with an empty `async_setup_entry` returning True, plus the manifest and `hacs.json` `{"name": "AliExpress Orders", "render_readme": true, "homeassistant": "2024.11.0"}`. `NOTICE` names ha-ukrposhta, ha-nova-post and ha-meest (MIT, ha-parcel-integrations). `tests/conftest.py` has the `auto_enable_custom_integrations` fixture.
- [x] **Step 6: Run:** `scripts/check.sh`. Expected: `✅ all local checks passed` (hassfest clean).
- [x] **Step 7: Owner writes the real numbers from the 2026-11-30 probe into `.hygiene-deny`.** Run `git status --ignored` and confirm `.hygiene-deny` is ignored.
- [x] **Step 8: Commit, then (after the owner confirms right before this outward step) create the remote and push.** `gh repo create OLDIN/ha-aliexpress-orders --public --source . --push`; set the description and the topics `home-assistant`, `hacs`, `aliexpress`, `ukrposhta`, `nova-poshta` (HACS validation needs them). Check that CI is green.

```bash
git add -A && git commit -m "chore: bootstrap aliexpress_orders repository"
```

### Task 2: Discovery: pagination, status values and sanitized fixtures

Every later parser test uses the fixtures from this task.

**Files:**
- Create: `tools/redact.py`, `tests/tools/test_redact.py`
- Create: `tools/ali_dump.py`. The owner runs it; it reuses the signing code from `tools/ali_probe.py` and writes **only** redacted JSON.
- Create: `tools/carrier_dump.py`. Claude runs it: these are public trackers, no secrets involved.
- Create: `tests/fixtures/aliexpress/{order_list_init.json,order_list_page2.json,tracking_*.json,README.md}`
- Create: `tests/fixtures/carriers/{ukrposhta_*.json,novaposhta_*.json,meest_*.xml,README.md}`

**Interfaces:**
- Produces: `tools/redact.Redactor().redact(node: Any) -> Any`. It is deterministic within one instance: the same real value always gets the same fake.
- Produces: `tests/fixtures/aliexpress/README.md` with these facts, which Tasks 3–4 rely on:
  1. the page-2 request: api, GET/POST, `data` keys;
  2. a table `utParams.args.orderStatus` ↔ `statusText` for every value seen;
  3. `packageItemList` field names;
  4. the `etaInfo` field and its unit;
  5. whether `_lang=uk_UA` returns Ukrainian `trackingDetailDesc`;
  6. whether the last 4 digits of `orderId` match across all orders.

- [x] **Step 1: Owner saves a sanitized HAR.** Open the orders page, click "View more orders" once, then DevTools → Network → Export HAR (sanitized). Claude checks the HAR has no `cookie` / `set-cookie` headers (reuse the scratchpad `har_check.py` logic), then prints only the mtop request lines (api, method, data keys) for the page-2 call. Record the result as fact 1.
- [x] **Step 2: Write the failing redaction tests** (all inputs invented):

```python
def test_tracking_numbers_get_consistent_fakes_of_same_format():
    r = Redactor()
    out = r.redact({"a": "RK123456785LV", "b": ["RK123456785LV", "AENM0012345678"]})
    assert out["a"] == out["b"][0] != "RK123456785LV"
    assert re.fullmatch(r"RK\d{9}LV", out["a"]) and re.fullmatch(r"AENM\d{10}", out["b"][1])


def test_order_ids_keep_length_and_change():
    out = Redactor().redact({"orderId": "3051234567891234"})
    assert len(out["orderId"]) == 16 and out["orderId"] != "3051234567891234"


def test_personal_fields_and_urls():
    out = Redactor().redact(
        {
            "receiverName": "Ivan",
            "phone": "+380...",
            "address": {"x": 1},
            "itemImgUrl": "https://ae01.alicdn.com/kf/S1.jpg",
            "storeName": "Shop",
            "itemTitle": "Real thing",
        }
    )
    assert out == {
        "receiverName": "REDACTED",
        "phone": "REDACTED",
        "address": "REDACTED",
        "itemImgUrl": "https://example.invalid/img/1.jpg",
        "storeName": "Store 1",
        "itemTitle": "Item 1",
    }


def test_numbers_inside_free_text():
    r = Redactor()
    fake = r.redact("RK123456785LV")
    assert r.redact("Parcel RK123456785LV arrived, code 1234567") == f"Parcel {fake} arrived, code 0000000"
```

- [x] **Step 3: Run the tests.** Expected: FAIL.
- [x] **Step 4: Implement `Redactor`.**
  - Keys matching `(?i)address|phone|mobile|email|receiver|contact|zip|post_?code|buyer.*name|login|member|nick` → `"REDACTED"`.
  - `orderId`, `tradeOrderId`, `orderLineId`, `productId`, `skuId` and any digit string ≥ 12 → fake digits of the same length.
  - S10 (`[A-Z]{2}\d{9}[A-Z]{2}`), `AENM\d+`, `AP\d+`, `LP\d+`, `20\d{12}` → same-format fakes.
  - `itemImgUrl` and any `alicdn.com` URL → `https://example.invalid/img/<n>.jpg`.
  - `storeName` → `Store <n>`; `itemTitle` → `Item <n>`; `skuAttrs` → `Option <n>`.
  - Remaining digit runs ≥ 6 inside text → zeros.
- [x] **Step 5: Write `tools/ali_dump.py`** (the owner runs it as `/opt/homebrew/bin/uv run tools/ali_dump.py ~/ali-cookies.txt`).
  - It fetches the init page, page 2 (request from fact 1), and `querydetail` for up to 8 orders, including one in each status seen.
  - It makes one extra `querydetail` call with `_lang=uk_UA`.
  - It writes redacted files only and prints just file names and facts 2–6, never cookies or raw values.
- [x] **Step 6: Owner runs it; Claude checks the output.** Claude greps the fixtures for names, street addresses and phone patterns, then runs `python3 tools/hygiene_check.py tests/fixtures/**/*`. Expected: no findings. Fill `tests/fixtures/aliexpress/README.md` with facts 1–6.
- [x] **Step 7: Write `tools/carrier_dump.py` and run it.** Fetch Ukrposhta for two S10 numbers and one unknown, and Nova Poshta (`Accept-Language: uk`) for one `AENM` number and one unknown. Real numbers come from `.hygiene-deny`, and the output goes through `Redactor`. The 404 bodies (`{"message":"Shipment not found"}`, `{"errors":{"errorMessage":"not_found"}}`) are saved as they are. Meest: copy one tracking XML fixture from ha-meest's tests with attribution in `tests/fixtures/carriers/README.md`, plus a hand-made empty `result_table` XML.
- [x] **Step 8: Run `pytest -q` and `scripts/check.sh`, then commit.**

```bash
git add tools tests && git commit -m "test: add redaction tool and sanitized AliExpress and carrier fixtures"
```

### Task 3: mtop client

**Files:**
- Create: `custom_components/aliexpress_orders/aliexpress/__init__.py`, `aliexpress/mtop.py`
- Test: `tests/aliexpress/test_mtop.py`

**Interfaces:**
- Produces, in `aliexpress/mtop.py`:
  - `class AliError(Exception)`, `class AliAuthError(AliError)`, `class AliCaptchaError(AliError)`, `class AliApiError(AliError)`;
  - `parse_cookie_header(raw: str) -> dict[str, str]`, `format_cookie_header(jar: dict[str, str]) -> str`;
  - `cookie_field(jar: dict[str, str], cookie: str, key: str) -> str | None`;
  - `gmt_offsets(now: datetime) -> tuple[str, str]`, e.g. `("GMT+0200", "GMT+02:00")`;
  - `class MtopClient(session: aiohttp.ClientSession, cookies: dict[str, str], on_cookies: Callable[[dict[str, str]], None] | None = None)` with property `cookies -> dict[str, str]` (a copy) and `async call(api: str, data: dict[str, Any], *, app_key: str, referer: str, method: Literal["GET", "POST"] = "GET") -> dict[str, Any]`, which returns the response's `data` object.
- Constants in `const.py`:
  - `MTOP_BASE = "https://acs.aliexpress.com/h5/{api}/1.0/"`;
  - `LIST_API = "mtop.aliexpress.trade.buyer.order.list"`, `LIST_APP_KEY = "24815441"`, `LIST_REFERER = "https://www.aliexpress.com/p/order/index.html"`;
  - `TRACK_API = "mtop.ae.ld.querydetail"`, `TRACK_APP_KEY = "12574478"`, `TRACK_REFERER = "https://www.aliexpress.com/p/tracking/index.html"`;
  - `USER_AGENT` = the Chrome 131 macOS string from `tools/ali_probe.py`.

- [x] **Step 1: Write failing tests** (with `aioclient_mock`; cookie values in tests are invented).

```python
def test_parse_cookie_header_shapes():
    for raw in ['cookie: a=1; _m_h5_tk=abc_1', '"a=1; _m_h5_tk=abc_1;"', 'a=1;\n _m_h5_tk=abc_1\n']:
        assert parse_cookie_header(raw) == {"a": "1", "_m_h5_tk": "abc_1"}

async def test_sign_matches_md5(aioclient_mock, freezer): ...
    # request params: sign == md5("abc&<t>&24815441&<data json without spaces>"), jsv 2.5.1, type originaljson

async def test_token_refresh_retries_once_and_reports_cookies(aioclient_mock):
    # 1st response: ret ["FAIL_SYS_TOKEN_EXOIRED::..."] + Set-Cookie _m_h5_tk=new_2; 2nd: ret ["SUCCESS::..."]
    # -> returns data; on_cookies called once with jar["_m_h5_tk"] == "new_2"; exactly 2 requests

async def test_error_classes(aioclient_mock):
    # "FAIL_SYS_SESSION_EXPIRED" -> AliAuthError; "RGV587_ERROR::SM" and "FAIL_SYS_USER_VALIDATE" -> AliCaptchaError;
    # "FAIL_BIZ_X" -> AliApiError; non-JSON body -> AliApiError; none of the messages contains "abc_1"

async def test_post_sends_data_in_body(aioclient_mock): ...
```

- [x] **Step 2: Run:** `.venv-ha/bin/pytest tests/aliexpress/test_mtop.py -q`. Expected: FAIL.
- [x] **Step 3: Implement.**
  - Port `call` from `tools/ali_probe.py` to aiohttp. The request has `Cookie`, `User-Agent`, `Referer` and `Accept: application/json`.
  - Token is the part of `_m_h5_tk` before `_`; sign is `md5(f"{token}&{t}&{app_key}&{payload}")`; the payload is `json.dumps(data, separators=(",", ":"), ensure_ascii=False)`.
  - Read `resp.cookies` into the jar. Call `on_cookies` once per `call` if any value changed.
  - `parse_cookie_header` strips a `cookie:` prefix, surrounding quotes, newlines and empty parts.
  - POST puts `data=<payload>` as a form body and keeps the other params in the query string.
- [x] **Step 4: Run the tests.** Expected: PASS. Then run `scripts/check.sh push`.
- [x] **Step 5: Commit.** `git commit -m "feat: async mtop client for AliExpress"`

### Task 4: Models and AliExpress parsers

**Files:**
- Create: `custom_components/aliexpress_orders/models.py`, `aliexpress/orders.py`, `aliexpress/codes.py`
- Test: `tests/test_models.py`, `tests/aliexpress/test_orders.py`, `tests/aliexpress/test_codes.py`

**Interfaces:**
- Produces, in `models.py` (all used by later tasks):
  - `class ParcelStatus(StrEnum)`: `AWAITING_SHIPMENT, IN_TRANSIT, AT_PICKUP_POINT, DELIVERED, RETURNING, PROBLEM, UNKNOWN` (values in lowercase snake case).
  - `class Carrier(StrEnum)`: `ALIEXPRESS = "aliexpress"`, `UKRPOSHTA = "ukrposhta"`, `NOVAPOSHTA = "novaposhta"`, `MEEST = "meest"`, `UNKNOWN = "unknown"`.
  - `@dataclass class Item`: `order_id: str`, `order_line_id: str`, `title: str`, `image: str | None`, `quantity: int`, `sku: str | None`, `store: str | None`.
  - `@dataclass class HistoryEvent`: `time: datetime`, `source: str`, `code: str`, `text: str`.
  - `@dataclass class Parcel`: `id: str`, `items: list[Item]`, `orders: list[str]`, `mail_no: str | None`, `origin_mail_no: str | None`, `shipping_method: str | None`, `carrier: Carrier`, `carrier_ref: str | None`, `carrier_since: datetime | None`, `status: ParcelStatus`, `status_text: str`, `location: str | None`, `eta: datetime | None`, `history: list[HistoryEvent]`, `delivered_at: datetime | None`, `created_at: datetime`, `updated_at: datetime`, `last_probe: datetime | None`, `last_ali_tracking: datetime | None`, `probe_now: bool`, `notified: set[str]`, with `to_dict() -> dict[str, Any]` and `@classmethod from_dict(d) -> Parcel` (ISO datetimes, sorted `notified`).
- Produces, in `aliexpress/orders.py`:
  - `class OrderState(StrEnum)`: `UNPAID, AWAITING_SHIPMENT, SHIPPED, FINISHED, CLOSED`;
  - frozen dataclasses `OrderLine(order_line_id, title, image, quantity, sku, product_id)`, `Order(order_id, state, status_text, store, lines: tuple[OrderLine, ...])`, `OrderPage(orders: tuple[Order, ...], has_more: bool, page_index: int)`, `AliEvent(time: datetime, code: str, text: str)`, `TrackingLine(mail_no, origin_mail_no, shipping_method, events: tuple[AliEvent, ...], eta: datetime | None, order_line_ids: tuple[str, ...] | None)`;
  - `parse_order_page(data: dict[str, Any]) -> OrderPage`;
  - `parse_tracking(data: dict[str, Any]) -> tuple[TrackingLine, ...]`;
  - `order_state(raw_status: str) -> OrderState`.
- Produces, in `aliexpress/codes.py`:
  - `ali_event_text(code: str, original: str) -> str`;
  - `ali_status(code: str) -> ParcelStatus | None`;
  - `TRIGGER_CODES = frozenset({"AE_CC_HO_OUT_SUCCESS", "AE_LH_POST_COLLECTION"})`.

- [x] **Step 1: Write failing tests.**
  - `test_parcel_roundtrip`: `Parcel.from_dict(p.to_dict()) == p`, including timezone-aware datetimes and `notified`.
  - `test_parse_init_page` on `order_list_init.json`: orders count, `has_more`, the first order's lines (redacted titles `Item N`), and `state` per the facts table.
  - `test_parse_page2` on `order_list_page2.json`: same shape.
  - `test_parse_tracking` on every `tracking_*.json`: mail numbers, events sorted ascending by time (ms → aware UTC), `eta` per fact 4, `order_line_ids` per fact 3 (or `None`).
  - `test_order_state_unknown_is_shipped`: `order_state("SOMETHING_NEW") is OrderState.SHIPPED`.
  - `test_codes`:
    - `ali_status("AE_GTMS_STA_SIGNED") is AT_PICKUP_POINT`; `ali_status("AE_GTMS_SIGNED") is DELIVERED`; `ali_status("AE_GTMS_DEL_FAILURE") is None`;
    - `ali_event_text("AE_GTMS_DEL_FAILURE", "x") == "Змінено на самовивіз"`; `ali_event_text("AE_SC_OUTBOUND", "Left") == "Сортувальний центр: Left"`; `ali_event_text("AE_NEW", "Raw") == "Raw"`.
- [x] **Step 2: Run the tests.** Expected: FAIL.
- [x] **Step 3: Implement the models and parsers.**
  - `parse_order_page` walks `data["data"]`. Orders come from components whose key starts with `pc_om_list_order_` (`fields`); pagination comes from `pc_om_list_body_` (`fields.hasMore`, `fields.pageIndex`).
  - `order_state` maps each value from the facts table to exactly one state; unknown values → `SHIPPED`, so they get tracked rather than hidden.
  - Exact code texts:
    - `AE_GTMS_STA_SIGNED` «Прибула в пункт видачі»
    - `AE_GTMS_SIGNED` «Вручено»
    - `AE_GTMS_DEL_FAILURE` «Змінено на самовивіз»
    - `AE_CC_HO_OUT_SUCCESS` «Скоро передадуть місцевому перевізнику»
    - `AE_LH_POST_COLLECTION` «Прийнято поштою»
  - Prefix labels, rendered as `"<label>: <original>"`:
    - `AE_GWMS_` «Склад AliExpress»
    - `AE_SC_` «Сортувальний центр»
    - `AE_CC_EX_` «Експортна митниця»
    - `AE_LH_` «Перевезення до країни призначення»
    - `AE_TD_TRANS_` «Транзитна країна»
- [x] **Step 4: Run the tests.** Expected: PASS. Then run `scripts/check.sh push`.
- [x] **Step 5: Commit.** `git commit -m "feat: parcel models and AliExpress order/tracking parsers"`

### Task 5: Carrier interface and Ukrposhta tracker

**Files:**
- Create: `custom_components/aliexpress_orders/carriers/__init__.py`, `carriers/base.py`, `carriers/ukrposhta.py`
- Test: `tests/carriers/test_base.py`, `tests/carriers/test_ukrposhta.py`

**Interfaces:**
- Produces, in `carriers/base.py`:
  - frozen `CarrierEvent(time: datetime, code: str, text: str, location: str | None)`;
  - frozen `CarrierResult(carrier: Carrier, carrier_ref: str, status: ParcelStatus, events: tuple[CarrierEvent, ...], location: str | None, eta: datetime | None)`;
  - `class CarrierError(Exception)`: network errors, non-404 HTTP errors and unexpected payloads. «Not found» is `None`, never this error;
  - `class CarrierTracker(Protocol)`: `carrier: Carrier`; `async track(number: str) -> CarrierResult | None`;
  - `guess_carriers(number: str) -> tuple[Carrier, ...]`.
- Produces, in `carriers/__init__.py`: `build_trackers(session: aiohttp.ClientSession) -> dict[Carrier, CarrierTracker]`. Task 7 adds Meest to it.
- Produces, in `carriers/ukrposhta.py`: `UkrposhtaTracker(session)`, `STATUS_MAP: dict[str, ParcelStatus]`, `UP_URL = "https://www.ukrposhta.ua/status-tracking/0.0.1/statuses?barcode={number}&lang=uk"`, `UP_BEARER = "c3e02b53-3b1d-386e-b676-141ffa054c57"`.

- [x] **Step 1: Write failing tests.**
  - `test_guess_carriers`:
    - `guess_carriers("RK000000001LV") == (UKRPOSHTA, NOVAPOSHTA, MEEST)`;
    - `guess_carriers("AENM0000000003") == (NOVAPOSHTA, UKRPOSHTA, MEEST)`;
    - `guess_carriers("XYZ123") == (UKRPOSHTA, NOVAPOSHTA, MEEST)`.
  - `test_ukrposhta_in_transit` (fixture): `carrier_ref` == the number; events ascending; event times are naive `date` read as `Europe/Kyiv`; text = `eventName.strip()`; location = `name.strip()` when `country` is «УКРАЇНА», otherwise `country.strip().title()`.
  - `test_ukrposhta_redirect_31300_is_in_transit`; `test_ukrposhta_return_leg` (`31200` and later → `RETURNING`); `test_ukrposhta_unknown_code_keeps_previous` (falls back to the last mapped code, or `UNKNOWN` if none).
  - `test_ukrposhta_not_found` (404 fixture → `None`); `test_server_error_raises` (500 and timeout → `CarrierError`).
- [x] **Step 2: Run the tests.** Expected: FAIL.
- [x] **Step 3: Implement.** Copy `_STATUS_MAP` and the return-leg rule from ha-ukrposhta `parcels.py` with an attribution comment, then change `"31300"` to `IN_TRANSIT`. Status comes from the last event by time.
- [x] **Step 4: Run the tests.** Expected: PASS. Then run `scripts/check.sh push`.
- [x] **Step 5: Commit.** `git commit -m "feat: carrier tracker interface and Ukrposhta tracker"`

### Task 6: Nova Poshta tracker

**Files:**
- Create: `custom_components/aliexpress_orders/carriers/novaposhta.py`; modify `carriers/__init__.py`
- Test: `tests/carriers/test_novaposhta.py`

**Interfaces:**
- Produces: `NovaPoshtaTracker(session)`, `STATUS_MAP`, `NP_URL = "https://api.novaposhta.ua/site/v.1.0/shipments/tracking/{number}"`. Requests send the header `Accept-Language: uk`.

- [x] **Step 1: Write failing tests.**
  - `test_novaposhta_at_locker` (fixture):
    - `carrier_ref` = top-level `number` (the TTN, fake `207…`);
    - events from `tracking[]`, ascending by `date` (ISO `Z` → aware UTC); event `text` = `event_name`, `code` = `code`;
    - the result's `location` = the last event's `division_name` or else `settlement_name`;
    - `eta` = `scheduled_delivery_date`;
    - status from the last event's `code` (`"8"` → `AT_PICKUP_POINT`, `"9"` → `DELIVERED`).
  - `test_novaposhta_flight_codes`: `"80"` and `"81"` map to `IN_TRANSIT`.
  - `test_novaposhta_not_found`: 404 → `None`.
  - `test_server_error_raises`.
- [x] **Step 2: Run the tests.** Expected: FAIL.
- [x] **Step 3: Implement.** Copy `_STATUS_MAP` from ha-nova-post `parcels.py` with attribution, add `"80"` and `"81"` → `IN_TRANSIT`, and register the tracker in `build_trackers`.
- [x] **Step 4: Run the tests.** Expected: PASS.
- [x] **Step 5: Commit.** `git commit -m "feat: Nova Poshta tracker (site API, Ukrainian texts)"`

### Task 7: Meest tracker

**Files:**
- Create: `custom_components/aliexpress_orders/carriers/meest.py`; modify `carriers/__init__.py`
- Test: `tests/carriers/test_meest.py`

**Interfaces:**
- Produces: `MeestTracker(session)`, `STATUS_MAP`, `MEEST_PAGE = "https://t.meest-group.com/n/{number}"`, `MEEST_GET = "https://t.meest-group.com/get.php?what=tracking&test&number={number}&lang=uk&ext_track=&chk={chk}"`.

- [x] **Step 1: Write failing tests.**
  - `test_meest_chk`: the page HTML contains `var salt = '0123456789abcdef0123456789abcdef'`; the POST URL carries `chk == md5(salt + number + salt)`.
  - `test_meest_parse` (ha-meest fixture): rows from `result_table/items`, sorted by `DateTimeAction`; `code` = `StatusCode`; `text` = `ActionMessages`; location = `City`; status via `STATUS_MAP`.
  - `test_meest_empty_is_none`: an empty `result_table` → `None`.
  - `test_meest_no_salt_raises`: no salt in the page → `CarrierError`.
- [x] **Step 2: Run the tests.** Expected: FAIL.
- [x] **Step 3: Implement.** Copy `STATUS_MAP` from ha-meest `status.py` with attribution. The POST has an empty body and `Accept: application/xml, text/xml`; parse with `xml.etree.ElementTree`.
- [x] **Step 4: Run the tests.** Expected: PASS.
- [x] **Step 5: Commit.** `git commit -m "feat: Meest tracker (best effort)"`

### Task 8: Parcel merge and status rules

**Files:**
- Create: `custom_components/aliexpress_orders/merge.py`
- Test: `tests/test_merge.py`

**Interfaces:**
- Consumes: the models from Task 4 and `CarrierResult` from Task 5.
- Produces:
  - frozen `ParcelChange(parcel_id: str, old_status: ParcelStatus | None, new_status: ParcelStatus, handed_over: bool)`;
  - `merge_ali(parcels: dict[str, Parcel], orders: Iterable[Order], tracking: Mapping[str, tuple[TrackingLine, ...]], now: datetime) -> list[ParcelChange]`: mutates `parcels`; `tracking` is keyed by `order_id` and covers only the orders fetched this sync;
  - `merge_carrier(parcel: Parcel, result: CarrierResult, now: datetime) -> ParcelChange | None`;
  - `purge(parcels: dict[str, Parcel], now: datetime) -> None`;
  - `visible(parcel: Parcel, now: datetime) -> bool`;
  - `parcel_title(parcel: Parcel) -> str`.

- [x] **Step 1: Write failing tests** (hand-built orders and lines with fake numbers).
  - `test_unshipped_order_becomes_pseudo_parcel`: id `order:<id>`, `AWAITING_SHIPMENT`.
  - `test_unpaid_and_closed_without_carrier_hidden`: `UNPAID` and `CLOSED` orders create no parcel. A `CLOSED` order whose parcel already has a carrier keeps it.
  - `test_pseudo_parcel_replaced_by_mail_no`: the new parcel `RK000000001LV` keeps `created_at`; the change has `old_status == AWAITING_SHIPMENT`.
  - `test_split_and_consolidation`: order A has lines a1 and a2 split into two lines (with `order_line_ids`); order B shares `RK000000001LV` with A's first line. Expected: two parcels, the first with items a1 and b1, the second with a2; no duplicates after merging twice.
  - `test_ali_status_rules`: `STA_SIGNED` → `AT_PICKUP_POINT`; `SIGNED` → `DELIVERED` with `delivered_at` = event time; `DEL_FAILURE` → `IN_TRANSIT`; no events but shipped → `IN_TRANSIT`.
  - `test_finished_order_closes_parcel`: a `FINISHED` order and a not-delivered parcel → `DELIVERED` with `delivered_at = now`.
  - `test_carrier_wins_after_handover`: after `merge_carrier` (UP `IN_TRANSIT`), a later Ali `STA_SIGNED` does not change the status; Ali `SIGNED` with a silent carrier → `DELIVERED`.
  - `test_merge_carrier_first_time_hands_over`: sets `carrier`, `carrier_ref`, `carrier_since = now`; `handed_over is True` only the first time.
  - `test_history_merged_sorted_dedup`: Ali and carrier events on one timeline, deduplicated by `(source, code, time)`; `status_text` = the newest text.
  - `test_trigger_code_sets_probe_now`.
  - `test_purge_and_visible`: delivered 15 days ago → not `visible`; delivered 61 days ago or `updated_at` 61 days ago → purged.
  - `test_parcel_title`: `"Item 1"`, `"Item 1 і ще 2"`; first title cut to 40 characters with `…`.
- [x] **Step 2: Run the tests.** Expected: FAIL.
- [x] **Step 3: Implement.** Items without `order_line_ids` take all lines of the order. Ali texts go through `ali_event_text`. History source is `"aliexpress"` or the carrier value.
- [x] **Step 4: Run the tests.** Expected: PASS. Then run `scripts/check.sh push`.
- [x] **Step 5: Commit.** `git commit -m "feat: merge orders, tracking and carrier data into parcels"`

### Task 9: Coordinator — AliExpress sync, store, captcha and auth

**Files:**
- Create: `custom_components/aliexpress_orders/store.py`, `coordinator.py`
- Modify: `const.py` (intervals), `strings.json` / translations (issue `captcha`)
- Test: `tests/test_coordinator_ali.py`

**Interfaces:**
- Consumes: `MtopClient` (Task 3), parsers (Task 4), `merge_ali` and `purge` (Task 8).
- Produces, in `store.py`:
  - `@dataclass StoredState(parcels: dict[str, Parcel], initialized: bool, last_ali_sync: datetime | None, last_forced_sync: datetime | None, paused_until: datetime | None, auth_notified: bool)`;
  - `ParcelStore(hass, entry_id)` with `async_load() -> StoredState` and `async_save(state) -> None`. The key is `f"{DOMAIN}.{entry_id}"`, version 1.
- Produces, in `coordinator.py`:
  - `ParcelsCoordinator(hass, entry, client: MtopClient, trackers: Mapping[Carrier, CarrierTracker], store: ParcelStore, notifier: ParcelNotifier | None)`, a `DataUpdateCoordinator[dict[str, Parcel]]` with `update_interval = timedelta(hours=1)`;
  - attributes `state: StoredState`, `ali_state: Literal["ok", "auth_failed", "captcha"]`;
  - `async async_sync_aliexpress(now: datetime, *, forced: bool = False) -> list[ParcelChange]`;
  - `async async_force_refresh() -> None` (filled in Task 12).
  - `ParcelNotifier` is a forward reference to Task 13. Until then, pass `None` and guard every use.
- Constants in `const.py`: `ALI_SYNC_INTERVAL = timedelta(hours=3)`, `FORCED_SYNC_MIN = timedelta(minutes=10)`, `ALI_CALL_GAP = 2.0`, `MAX_LIST_PAGES = 5`, `CAPTCHA_PAUSE = timedelta(hours=6)`, `ALI_TRACKING_RECHECK = timedelta(hours=24)`.

- [x] **Step 1: Write failing tests** (mock `MtopClient.call` by api; patch `asyncio.sleep`; use `freezer`).
  - `test_sync_fetches_pages_until_no_unfinished`: page 1 has unfinished orders and `has_more`; page 2 has only FINISHED/CLOSED → no page 3. Never more than `MAX_LIST_PAGES`.
  - `test_tracking_only_for_needed_orders`: `querydetail` runs for unfinished orders whose parcels have no carrier, or whose `last_ali_tracking` is older than 24 h; it does not run for FINISHED/CLOSED or for parcels with a carrier and a fresh `last_ali_tracking`.
  - `test_sync_respects_interval`: a second update within 3 h makes no `LIST_API` call; with `forced=True` it does, unless the last forced sync was less than 10 min ago.
  - `test_captcha_pauses_and_raises_issue`: `AliCaptchaError` → `ali_state == "captcha"`, `paused_until = now + 6h`, issue `captcha_<entry_id>` exists, no AliExpress calls until then. The next success deletes the issue.
  - `test_auth_failure_keeps_carriers_and_notifies_once`: `AliAuthError` → `entry.async_start_reauth` called once and `ali_state == "auth_failed"`; the update still succeeds (carrier polling, added in Task 10, keeps running); the notifier's `async_session_expired` is called once across two updates; it is called again after a later successful sync and a new failure.
  - `test_cookie_changes_persist`: `on_cookies` → `entry.data["cookie"]` updated without a reload.
  - `test_first_sync_marks_initialized`: after the first successful sync, `state.initialized is True` and the store is saved.
- [x] **Step 2: Run the tests.** Expected: FAIL.
- [x] **Step 3: Implement.**
  - The list request sends `{"statusTab": None, "renderType": "init", "clientPlatform": "pc", "shipToCountry": region, "_lang": lang, "timeZone": gmt_offsets(now)[0]}`.
  - The tracking request sends `{"tradeOrderId": oid, "tradeOrderLineId": "", "terminalType": "PC", "needPageDisplayInfo": True, "timeZone": gmt_offsets(now)[1], "_lang": lang, "_currency": "USD"}`.
  - `region` and `lang` come from cookie `aep_usuc_f` (`region`, `b_locale`), with defaults `"UA"` and `"en_US"`; use `uk_UA` if fact 5 says it works. Page 2 follows fact 1.
  - Sleep `ALI_CALL_GAP` between AliExpress calls. AliExpress failures never raise `UpdateFailed` while carriers can still run.
- [x] **Step 4: Run the tests.** Expected: PASS.
- [x] **Step 5: Commit.** `git commit -m "feat: coordinator syncs AliExpress with backoff, reauth and persistence"`

### Task 10: Coordinator — carrier detection, polling and events

**Files:**
- Modify: `custom_components/aliexpress_orders/coordinator.py`, `const.py`
- Test: `tests/test_coordinator_carriers.py`

**Interfaces:**
- Consumes: `guess_carriers`, the trackers, `merge_carrier`.
- Produces:
  - `async async_poll_carriers(now: datetime) -> list[ParcelChange]`;
  - event types in `const.py`: `EVENT_STATUS_CHANGED = "aliexpress_orders_parcel_status_changed"` (data: `parcel_id`, `old_status`, `new_status`, `carrier`, `title`) and `EVENT_HANDED_OVER = "aliexpress_orders_parcel_handed_over"` (data: `parcel_id`, `carrier`, `carrier_ref`, `title`);
  - constants `QUIET_START = time(0, 0)`, `QUIET_END = time(6, 0)`, `PROBE_INTERVAL = timedelta(hours=6)`.

- [x] **Step 1: Write failing tests.**
  - `test_known_carrier_polled_hourly_not_at_night`: at 03:00 local, no tracker calls; at 07:00, one call per parcel with a carrier that is not delivered.
  - `test_detection_order_and_cache`: for an S10 number, UP returns `None` and NP returns a result → carrier is NP; the next updates never call UP for this parcel.
  - `test_probe_interval_and_trigger`: a parcel without a carrier is probed again only after 6 h, but immediately after `probe_now` is set by a trigger code.
  - `test_carrier_error_keeps_parcel`: `CarrierError` → status, carrier and `last_probe` unchanged; the update does not fail.
  - `test_events_fired_after_first_sync_only`: no events on the first sync; then exactly one `handed_over` and one `status_changed` for the first carrier result.
  - `test_restart_keeps_state_and_dedupe`: build a coordinator, sync, save; build a new coordinator from the same store. Parcels, history, carrier and `notified` are equal, and no event fires for unchanged parcels.
- [x] **Step 2: Run the tests.** Expected: FAIL.
- [x] **Step 3: Implement.** `_async_update_data` runs AliExpress sync when it is due and not paused, then carrier polling and detection, then `purge`, then saves. Events and pushes fire only when `state.initialized` was already `True` before this update. Carrier calls go one after another with a 1 s gap.
- [x] **Step 4: Run the tests.** Expected: PASS. Then run `scripts/check.sh push`.
- [x] **Step 5: Commit.** `git commit -m "feat: detect and poll Ukrainian carriers, fire parcel events"`

### Task 11: Config flow, reauth, setup and unload

**Files:**
- Create: `custom_components/aliexpress_orders/config_flow.py`
- Modify: `__init__.py`, `strings.json`, `translations/en.json`, `translations/uk.json`
- Test: `tests/test_config_flow.py`, `tests/test_init.py`

**Interfaces:**
- Produces:
  - `AliExpressOrdersConfigFlow(ConfigFlow, domain=DOMAIN)`, `VERSION = 1`, steps `user`, `reauth` and `reauth_confirm`, each with one field `cookie` (multiline text selector);
  - errors `invalid_cookie` (empty after parsing), `invalid_auth`, `captcha`, `cannot_connect`;
  - entry data `{"cookie": format_cookie_header(jar)}`, title `"AliExpress"`;
  - `unique_id` = the shared last 4 digits of the order ids on the first page, if fact 6 holds and there are orders; otherwise `None`;
  - `type AliExpressOrdersConfigEntry = ConfigEntry[ParcelsCoordinator]` with `entry.runtime_data`;
  - `async_setup_entry` creates a per-entry session `async_create_clientsession(hass, cookie_jar=aiohttp.DummyCookieJar())`, then `MtopClient`, `build_trackers(async_get_clientsession(hass))`, `ParcelStore`, the notifier (Task 13; `None` until then) and the coordinator, then runs `async_config_entry_first_refresh` and forwards `Platform.SENSOR`.
  - `async_setup` registers the WebSocket API, frontend and services once (filled in Tasks 12 and 14).
- Field description copy (uk): «Відкрий aliexpress.com, увійди, DevTools → Network → будь-який запит до aliexpress.com → Request Headers → скопіюй значення `cookie` повністю». en: the same in English.

- [x] **Step 1: Write failing tests.**
  - `test_user_flow_creates_entry` (validation mocked): data holds the normalized cookie; title «AliExpress».
  - `test_user_flow_errors`: each of the four errors comes back on the form.
  - `test_duplicate_account_aborts`: `already_configured`.
  - `test_reauth_updates_cookie_and_reloads`: `reauth_successful`; entry data replaced; entry reloaded.
  - `test_setup_and_unload`: an entry with mocked network reaches `ConfigEntryState.LOADED`; `entry.runtime_data` is a `ParcelsCoordinator`; unload returns True. Task 12 adds the sensor assertions.
  - `test_setup_does_not_log_cookie`: `caplog` text does not contain the cookie value.
- [x] **Step 2: Run the tests.** Expected: FAIL.
- [x] **Step 3: Implement.** Validation runs one `LIST_API` call through a temporary `MtopClient` on a fresh session with `DummyCookieJar`.
- [x] **Step 4: Run the tests.** Expected: PASS. Then run `scripts/check.sh push` (hassfest checks strings).
- [x] **Step 5: Commit.** `git commit -m "feat: config flow with cookie paste and reauth"`

### Task 12: Sensors, refresh service and diagnostics

**Files:**
- Create: `custom_components/aliexpress_orders/sensor.py`, `services.py`, `services.yaml`, `diagnostics.py`, `icons.json`
- Modify: `coordinator.py` (`async_force_refresh`), strings and translations
- Test: `tests/test_sensor.py`, `tests/test_services.py`, `tests/test_diagnostics.py`

**Interfaces:**
- Produces sensors per entry. Device «AliExpress Orders», `entry_type` service, `has_entity_name`. For the first account the entity ids must be:
  - `sensor.aliexpress_orders_in_transit`: count of `IN_TRANSIT`, `PROBLEM`, `RETURNING` and `UNKNOWN`;
  - `sensor.aliexpress_orders_awaiting_pickup`: count of `AT_PICKUP_POINT`; attribute `parcels: [{"title", "carrier", "location", "since"}]`;
  - `sensor.aliexpress_orders_awaiting_shipment`: count of `AWAITING_SHIPMENT`;
  - `sensor.aliexpress_orders_last_sync`: timestamp, diagnostic category.
- Produces: service `aliexpress_orders.refresh` (no fields). It calls `async_force_refresh` on every loaded entry, which always polls carriers and runs the AliExpress sync only if the last forced sync was ≥ 10 min ago.
- Produces: `async_get_config_entry_diagnostics` with `cookie` redacted. Parcels go through `async_redact_data` for `mail_no`, `origin_mail_no`, `carrier_ref`, `orders`, `order_id`, `order_line_id`, `image`, `title`.

- [x] **Step 1: Write failing tests.** The four entity ids with their states and attributes for a seeded coordinator. `test_refresh_rate_limited`: a second call within 10 min makes no `LIST_API` call but still polls carriers. `test_diagnostics_redacted`: neither the cookie value nor `RK000000001LV` appears in the JSON dump.
- [x] **Step 2: Run the tests.** Expected: FAIL.
- [x] **Step 3: Implement.**
- [x] **Step 4: Run the tests.** Expected: PASS. Then run `scripts/check.sh push`.
- [x] **Step 5: Commit.** `git commit -m "feat: parcel count sensors, refresh service, redacted diagnostics"`

### Task 13: Push notifications via ha-notify-subscriptions

**Files:**
- Create: `custom_components/aliexpress_orders/notify.py`
- Modify: `coordinator.py` (call the notifier on changes), `__init__.py` (create the notifier)
- Test: `tests/test_notify.py`

**Interfaces:**
- Produces:
  - `TOPIC_ID = "parcels"`;
  - `Moment = Literal["handed_over", "at_pickup_point", "problem"]`;
  - `moments_for(change: ParcelChange) -> list[Moment]`: `handed_over` if `change.handed_over`; `at_pickup_point` if the new status is `AT_PICKUP_POINT`; `problem` if the new status is in `{PROBLEM, RETURNING}`;
  - `message_for(parcel: Parcel, moment: Moment) -> tuple[str, str]`;
  - `class ParcelNotifier(hass)` with its own domain-level `Store` (key `f"{DOMAIN}.notify"`, data `{"topic_created": bool}`), `async async_ensure_topic() -> None`, `async async_parcel_moment(parcel: Parcel, moment: Moment) -> None` (skips moments already in `parcel.notified`, then adds the moment) and `async async_session_expired() -> None`.
- Exact copy (`{title}` = `parcel_title(parcel)`):
  - handed_over: title `f"📦 Посилка в {LOC[carrier]}"`, where `LOC = {UKRPOSHTA: "Укрпошті", NOVAPOSHTA: "Новій пошті", MEEST: "Meest"}`; message `f"{title} ({mail_no})"`. For Ukrposhta, append `"\nМожна переадресувати на поштомат у застосунку Укрпошти."`
  - at_pickup_point: title `"📬 Чекає на отримання"`; message `f"{title}\n{location}"`, with the location line omitted when there is none.
  - problem: title `"⚠️ Проблема з посилкою"`; message `f"{title} ({mail_no}): {status_text}"`.
  - session: title `"AliExpress: сесія закінчилась"`; message `"Встав cookies заново: Налаштування → Пристрої та служби → AliExpress Orders."`
- Topic is created via `notify_subscriptions.set_topic` with `{"id": "parcels", "name": "Посилки", "icon": "mdi:package-variant-closed", "default_mode": "off"}`. Owner's decision 2026-11-30: parcel pushes are the owner's only. Today that means the topic is off by default and only the owner subscribes; once ha-notify-subscriptions gets private topics (`allowed_users`, its own TODO), the owner limits «Посилки» to themselves. So the integration creates the topic **once per HA install** (domain-level flag, shared by all entries, kept across restarts and re-adding the integration) and never calls `set_topic` again, so a later access restriction is never overwritten. If the owner deletes the topic, it is not recreated, and a failing `send` is logged at debug level, not raised. It is called only when `hass.services.has_service("notify_subscriptions", "send")`. This admin service accepts calls without a user context.

- [x] **Step 1: Write failing tests** (`async_mock_service(hass, "notify_subscriptions", "send" | "set_topic")`).
  - `test_messages_exact`: all four texts, including the Ukrposhta reminder line and the omitted location line.
  - `test_topic_created_once`: two entries and a restart (new `ParcelNotifier` on the same storage) → exactly one `set_topic` call, with `default_mode == "off"`.
  - `test_send_failure_is_not_raised`: the `send` mock raises `ServiceValidationError` (unknown topic) → `async_parcel_moment` returns normally, and the moment is still marked in `notified`.
  - `test_moment_deduplicated`.
  - `test_no_notify_subscriptions_is_silent`: no service → no error, no calls.
  - `test_first_sync_silent`: coordinator with a mocked notifier → no calls on the first sync.
- [x] **Step 2: Run the tests.** Expected: FAIL.
- [x] **Step 3: Implement.**
- [x] **Step 4: Run the tests.** Expected: PASS. Then run `scripts/check.sh push`.
- [x] **Step 5: Commit.** `git commit -m "feat: push key parcel moments through notify_subscriptions"`

### Task 14: WebSocket subscription and card resource

**Files:**
- Create: `custom_components/aliexpress_orders/websocket.py`, `frontend.py`, `frontend/aliexpress-orders-card.js` (placeholder element that renders nothing yet)
- Modify: `__init__.py` (`async_setup` registers both)
- Test: `tests/test_websocket.py`, `tests/test_frontend.py`

**Interfaces:**
- Produces: WS command `aliexpress_orders/subscribe`. It sends `parcels_view(hass, now)` immediately and again after every coordinator update and every entry load or unload; unsubscribing removes all listeners.
- Produces: `parcels_view(hass, now) -> dict[str, Any]`:

```python
{"accounts": [{"entry_id": str, "title": str, "state": "ok" | "auth_failed" | "captcha", "last_sync": iso | None}],
 "parcels": [{"id", "title", "items": [{"title", "image", "quantity", "sku", "order_url"}], "mail_no", "carrier",
              "carrier_since", "status", "status_text", "location", "eta", "delivered_at", "updated_at",
              "history": [{"time", "source", "text"}]}]}   # only visible() parcels, all entries merged
```

  `order_url = f"https://www.aliexpress.com/p/order/detail.html?orderId={order_id}"`. Times are ISO strings.
- Produces: `frontend.async_register_frontend(hass)`, a copy of the notify-subscriptions version with `STATIC_URL = "/aliexpress_orders_static"` and `CARD_FILE = "aliexpress-orders-card.js"`.

- [x] **Step 1: Write failing tests.**
  - `test_subscribe_sends_and_updates`: initial message, then a second one after `coordinator.async_set_updated_data`.
  - `test_view_hides_old_delivered_and_merges_entries`.
  - `test_resource_registered_once_with_version` (the same cases as notify-subscriptions `test_frontend.py`).
- [x] **Step 2: Run the tests.** Expected: FAIL.
- [x] **Step 3: Implement.**
- [x] **Step 4: Run the tests.** Expected: PASS. Then run `scripts/check.sh push`.
- [x] **Step 5: Commit.** `git commit -m "feat: websocket parcel feed and card resource registration"`

### Task 15: Card look, decided with the owner

**Files:**
- Create: `docs/card-design.md` (the chosen variant, with a screenshot or description)
- Modify: the spec's «Картка «Посилки»» section: link to `docs/card-design.md`

- [x] **Step 1: Ask the owner, in a message of its own, whether to open a browser tab with mockups.** This is the brainstorming visual companion: read `visual-companion.md` from the brainstorming skill before starting it.
- [x] **Step 2: Show 2–3 variants built from the sections in the spec** (waiting at pickup → in transit → awaiting shipment → received, collapsed). Each variant renders the same invented data: fake numbers and the titles «Паяльник T12», «Кабель USB-C», «Лампа». Variants differ in row density, how photos are shown and how the route is expanded.
- [x] **Step 3: Write down the owner's choice and any changes in `docs/card-design.md`,** including mobile width behaviour. Commit: `git commit -m "docs: chosen card design"`

### Task 16: Card implementation

**Files:**
- Modify: `custom_components/aliexpress_orders/frontend/aliexpress-orders-card.js`
- Create: `tests/js/aliexpress-orders-card.test.js`, `tests/js/__snapshots__/*.png`, `tests/js/fonts/` (copied from notify-subscriptions)

**Interfaces:**
- Consumes: the `aliexpress_orders/subscribe` payload (Task 14) and `docs/card-design.md` (Task 15).
- Produces: `custom:aliexpress-orders-card` with config `{title?: string}` (default «Посилки» / "Parcels") and the strings `uk` and `en`, chosen by `hass.locale.language`.

- [x] **Step 1: Write failing tests.** Reuse the `fakeHass` with `subscribeMessage` from notify-subscriptions; data is invented.
  - `renders sections in order with counts`: at pickup, in transit (problem rows marked with class `problem`), awaiting shipment, received (collapsed until tapped).
  - `eta only when present`: a row without `eta` contains no date text.
  - `expands the merged route`: history newest first, each item labelled with its source («AliExpress», «Укрпошта», «Нова пошта», «Meest»).
  - `copy button`: `navigator.clipboard.writeText` called with `mail_no`.
  - `account warning`: an account with state `auth_failed` shows «Сесія AliExpress закінчилась — встав cookies заново»; with state `captcha` it shows «AliExpress просить капчу — відкрий сайт у браузері».
  - `english`: with `language: 'en'`, the headings are in English.
  - `unsubscribes on disconnect`.
  - snapshots `list.png`, `expanded.png` and `mobile.png` (width 375).
- [x] **Step 2: Run:** `npm test`. Expected: FAIL.
- [x] **Step 3: Implement the card as `docs/card-design.md` describes.** It is a vanilla `HTMLElement` with shadow DOM and HA theme variables, like notify-subscriptions.
- [x] **Step 4: Run** `npm test` (new snapshots are written; look at them), then `scripts/check.sh`. Expected: all pass.
- [x] **Step 5: Commit.** `git commit -m "feat: Parcels dashboard card"`

### Task 17: Docs, release and live check

**Files:**
- Create: `README.md` (English, like the other repos: what it does, install via HACS custom repository, setup with the cookie, card YAML, events, sensors, the topic `parcels`, privacy notes, development), `RELEASE_NOTES_0.1.0.md`
- Modify: vault note `ha-parcels.md` (tick the TODOs this release proves)

- [x] **Step 1: Write the README and release notes.** Run `scripts/check.sh` and `python3 tools/hygiene_check.py $(git ls-files)`. Expected: clean.
- [ ] **Step 2: Release.** Open a PR and get CI green. After the owner says yes, merge; tag `v0.1.0` via `scripts/bump_version.py` and the Release workflow.
- [ ] **Step 3: Owner installs.** HACS → Custom repositories → `https://github.com/OLDIN/ha-aliexpress-orders`, install, restart. Add the integration and paste the cookie in the HA UI (the owner does this; Claude never sees the cookie). Put the card on a «Посилки» view. The owner subscribes to the topic «Посилки» in their notify-subscriptions card (All mine or picked devices); nobody else is subscribed.
- [ ] **Step 4: Live check with the owner.** Claude checks through the HA API, using entity states and the WS payload shape, never the entry data.
  - Parcels appear without typing numbers.
  - An S10 parcel shows «Укрпошта» and an `AENM` parcel shows «Нова пошта».
  - Routes show both sources.
  - The sensors have the expected counts.
  - `notify_subscriptions.test` with topic `parcels` reaches the phone.
  - Record in the vault note how long the session lived since setup (TODO «скільки живуть cookies»). Tick it only once a reauth actually happened or 7 days passed without one.
