"""Save redacted responses of the public carrier trackers for the owner's parcels (local only, git-ignored).

No secrets are involved: these trackers are public. Real tracking numbers are read from the
git-ignored `.hygiene-deny` and never printed; the saved files carry only fakes (see redact.py).

    python3 tools/carrier_dump.py      # from the repository root
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote

from redact import Redactor

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "tests" / "fixtures" / "private" / "carriers"  # git-ignored
UP_URL = "https://www.ukrposhta.ua/status-tracking/0.0.1/statuses?barcode={}&lang=uk"
UP_AUTH = {"Authorization": "Bearer c3e02b53-3b1d-386e-b676-141ffa054c57"}
NP_URL = "https://api.novaposhta.ua/site/v.1.0/shipments/tracking/{}"
MEEST_PAGE = "https://t.meest-group.com/n/{}"
MEEST_GET = "https://t.meest-group.com/get.php?what=tracking&test&number={}&lang=uk&ext_track=&chk={}"
UNKNOWN_S10 = "RC123456785EE"
UNKNOWN_NP = "AENM0000000003"
S10 = re.compile(r"^[A-Z]{2}\d{9}[A-Z]{2}$")


def fetch(url: str, headers: dict[str, str] | None = None, data: bytes | None = None) -> tuple[int, bytes]:
    request = urllib.request.Request(url, data=data, headers={"User-Agent": "Mozilla/5.0", **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as err:
        return err.code, err.read()
    except (TimeoutError, urllib.error.URLError) as err:
        print("request failed:", type(err).__name__)
        return 0, b""


def scrub_places(node):
    """Office numbers and postal codes point at the owner's neighbourhood: replace their digits."""
    if isinstance(node, dict):
        out = {}
        for key, value in node.items():
            if key in ("index", "divisionId", "settlement_external_id") and isinstance(value, str) and value:
                out[key] = "00000"
            elif key in ("name", "division_name", "event_name", "eventName") and isinstance(value, str):
                out[key] = re.sub(r"\d+", "1", value)
            else:
                out[key] = scrub_places(value)
        return out
    if isinstance(node, list):
        return [scrub_places(item) for item in node]
    return node


def save(name: str, payload) -> None:
    (OUT / name).write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("saved", name)


def main() -> int:
    deny = [line.split("#", 1)[0].strip() for line in (ROOT / ".hygiene-deny").read_text().splitlines()]
    s10 = [n for n in deny if S10.match(n)]
    np_numbers = [n for n in deny if n.startswith("AENM")]
    OUT.mkdir(parents=True, exist_ok=True)
    redactor = Redactor()

    saved_up = 0
    for number in s10:
        if saved_up == 2:
            break
        status, body = fetch(UP_URL.format(quote(number)), UP_AUTH)
        if status == 200:
            saved_up += 1
            save(f"ukrposhta_{saved_up}.json", redactor.redact(scrub_places(json.loads(body))))
    status, body = fetch(UP_URL.format(UNKNOWN_S10), UP_AUTH)
    print("ukrposhta unknown:", status)
    save("ukrposhta_not_found.json", json.loads(body))

    for i, number in enumerate(np_numbers[:1], start=1):
        status, body = fetch(NP_URL.format(quote(number)), {"Accept-Language": "uk"})
        print("novaposhta:", status)
        save(f"novaposhta_{i}.json", redactor.redact(scrub_places(json.loads(body))))
    status, body = fetch(NP_URL.format(UNKNOWN_NP), {"Accept-Language": "uk"})
    print("novaposhta unknown:", status)
    save("novaposhta_not_found.json", json.loads(body))

    # Meest: the real "nothing found" answer for a fake number (no real Meest parcel yet)
    status, page = fetch(MEEST_PAGE.format(UNKNOWN_S10))
    salt = re.search(rb"var salt = '([0-9a-f]{32})'", page)
    if salt:
        chk = hashlib.md5(f"{salt[1].decode()}{UNKNOWN_S10}{salt[1].decode()}".encode()).hexdigest()
        status, body = fetch(MEEST_GET.format(UNKNOWN_S10, chk), {"Accept": "application/xml, text/xml"}, b"")
        print("meest unknown:", status)
        (OUT / "meest_empty.xml").write_bytes(body)
        print("saved meest_empty.xml")
    return 0


if __name__ == "__main__":
    sys.exit(main())
