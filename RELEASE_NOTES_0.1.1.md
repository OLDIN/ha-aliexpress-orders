# 0.1.1 — first complete release

v0.1.0 was an early automatic build from the middle of development; this is the first release to install.

- AliExpress orders become parcels by themselves, from the account's web session (paste the `cookie` header once).
- The Ukrainian carrier is found automatically (Ukrposhta, Nova Poshta, Meest) and tracked through its public tracking.
- One timeline per parcel, AliExpress and carrier events together, in Ukrainian.
- Dashboard card «Посилки» (`custom:aliexpress-orders-card`): sections, the latest event with place and time,
  a 4-step stage bar, the whole route on tap; light and dark themes, Ukrainian and English.
- Sensors (in transit, awaiting pickup, awaiting shipment, last sync), events, the `aliexpress_orders.refresh` action.
- Pushes through Notify Subscriptions (topic «Посилки», off by default).
- Expired session → re-authentication and a push; captcha → AliExpress paused for 6 hours, carriers keep working.
