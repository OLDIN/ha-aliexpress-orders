# 0.2.0

- New: a Chrome extension (`extension/`) passes fresh AliExpress cookies to Home Assistant after a successful sign-in
  check, so they no longer have to be copied from DevTools. An expired session comes back without re-authentication.
- It is off until you open **AliExpress Orders → Configure**, which shows a secret webhook address and a token for the
  extension (new ones can be issued there). Only `https` addresses are accepted by the extension, and Home Assistant
  accepts only cookies of the same AliExpress account
  (an entry that does not know its account yet, because it had no orders, takes the account of the first push).
- Setup: `extension/README.md`.
