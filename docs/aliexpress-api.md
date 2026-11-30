# AliExpress web API (mtop): what the integration relies on

Learned from the orders and tracking pages (2026-11-30). Only shapes and meanings are recorded here; the
test fixtures are synthetic (`tools/make_fixtures.py`).

- **Host and signing:** `https://acs.aliexpress.com/h5/<api>/1.0/`, `sign = md5(token & t & appKey & data)`, where
  `token` is the part of the `_m_h5_tk` cookie before `_`. A `FAIL_SYS_TOKEN_EMPTY/EXOIRED` answer sets a new
  `_m_h5_tk`; repeat once. `FAIL_SYS_SESSION_EXPIRED` means the login is gone; `RGV587…` / `USER_VALIDATE` is a captcha.
- **Order list, first page:** GET `mtop.aliexpress.trade.buyer.order.list` (appKey `24815441`), data
  `{statusTab: null, renderType: "init", clientPlatform: "pc", shipToCountry, _lang, timeZone: "GMT+0200"}`.
  The answer's `data` has `container, data, endpoint, global, hierarchy, linkage, reload`; `data` holds blocks:
  `pc_om_list_order_<orderId>` (tag `pc_om_list_order`), `pc_om_list_body_<id>` (`fields.hasMore, pageIndex, pageSize`),
  `pc_om_list_header_action_<id>`, `pc_om_list_header_<id>`. Ten orders per page.
- **Next pages:** POST the same API with extra query parameters `post=1, isSec=1, needLogin=true, ecode=1` and data
  `{"params": json({"data": json({<body block with fields.pageIndex = N>, <header_action block>}), "linkage": json(linkage),
  "hierarchy": json(hierarchy), "endpoint": json(endpoint), "operator": <body block name>}), "shipToCountry", "_lang"}`,
  everything taken from the previous page (format as in TiberioG/AliExpress-Order-Export, MIT; verified live).
- **Order fields:** `orderId, statusText, storeName, orderDateText, utParams.args.orderStatus, orderLines[]`
  with `orderLineId, productId, skuId, itemTitle, itemImgUrl, quantity, skuAttrs[{name, text}]`.
  `orderStatus` seen: `8` = «Awaiting delivery», `9` = «Completed».
- **The last 4 digits of every `orderId` of one account are the same** (the buyer suffix): the account's unique id.
- **Tracking:** GET `mtop.ae.ld.querydetail` (appKey `12574478`), data `{tradeOrderId, tradeOrderLineId: "",
  terminalType: "PC", needPageDisplayInfo: true, timeZone: "GMT+02:00", _lang, _currency}`.
  `module.trackingDetailLineList[]`: `mailNo, originMailNo, logisticsCarrierName` (the shipping method, not the carrier),
  `logisticsCpInfo.cpName` (the local carrier, «Ukrposhta» / «Nova», once AliExpress knows it),
  `detailList[]` newest first with `time` (ms), `trackingPrimaryCode` (sometimes absent), `trackingName`,
  `trackingDetailDesc`; `etaInfo.beginEtaTime/endEtaTime` (ms); `packageItemList[]` with
  `count, itemId, itemPic, itemTitle, skuDesc, skuId` (no order line id: match by `skuId`).
  Several orders can share one `mailNo`; each order's tracking then lists only its own items.
- **`_lang: uk_UA`** on tracking returns Ukrainian `trackingName` / `trackingDetailDesc`.
- `linkage.common.queryParams/submitParams/validateParams` are gzip+base64 page state (module ids, page index,
  status tab, time zone); `linkage.signature` is a page hash. They are never put into fixtures.
