"""Turn real AliExpress and carrier responses into fixtures that are safe for a public repository.

Personal fields become "REDACTED"; ids, tracking numbers and image URLs get fakes of the same shape.
One `Redactor` maps the same real value to the same fake everywhere, so links between responses
(an order id in the list and in its tracking, a tracking number in Ali and in the carrier) survive.
"""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

REDACTED = "REDACTED"
REDACTED_BLOB = "REDACTED_BLOB"
# Compressed or signed page state (gzip in base64 starts with "H4sI"; mtop prefixes it with "^^$$…{$_$}"):
# nothing can be checked inside, so it never goes into a fixture
_BLOB = re.compile(r"H4sI|^\^\^\$\$")
_BLOB_KEYS = frozenset({"signature"})

_PERSONAL_KEY = re.compile(
    r"address|phone|mobile|email|receiver|contact|zip|post_?code|buyer.*name|login|member|nick", re.IGNORECASE
)
# Keys whose name ends in a time or date (beginEtaTime, orderDateText, timeText, scheduled_delivery_date);
# "orderDetailUrl" must not match, so no bare "eta"
_TIME_KEY = re.compile(r"(?:^|_|[a-z])(?:[Tt]ime|[Dd]ate|[Ss]tamp)(?:Str|Text|Stamp)?$")
_ID_KEYS = frozenset({"orderId", "tradeOrderId", "orderLineId", "productId", "skuId", "itemId"})
_LABEL_KEYS = {"storeName": "Store", "itemTitle": "Item", "skuAttrs": "Option", "skuDesc": "Option"}

# One pass over the text, so fakes that were just inserted are never redacted again
_IN_TEXT = re.compile(
    r"\b(?P<s10>[A-Z]{2}\d{9}[A-Z]{2})\b"  # S10 postal number: keep the letters
    r"|\b(?P<prefixed>(?:AENM|AP|LP)\d{8,})\b"  # Nova Poshta Global, Cainiao: keep the prefix
    r"|\b(?P<ttn>20\d{12})\b"  # Nova Poshta waybill
    r"|(?P<long>\d{12,})"  # order and other ids
    r"|(?P<run>\d{6,})"  # anything else long enough to identify someone
)
_IMAGE_URL = re.compile(r"alicdn\.com|aliexpress-media\.com/kf/")
_URL = re.compile(r"^(?:https?:)?//")
_KEY_DIGITS = re.compile(r"\d{6,}")


class Redactor:
    """Deterministic redaction: the same real value always gets the same fake."""

    def __init__(self) -> None:
        self._fakes: dict[str, str] = {}
        self._labels: dict[tuple[str, str], str] = {}
        self._counters: defaultdict[str, int] = defaultdict(int)

    def redact(self, node: Any, key: str | None = None) -> Any:
        if isinstance(node, dict):
            return {self._key(k): self._field(k, v) for k, v in node.items()}
        if isinstance(node, list):
            return [self.redact(item, key) for item in node]
        if isinstance(node, str):
            if key is not None and _TIME_KEY.search(key):
                return node
            return self._text(node)
        return node

    def _field(self, key: str, value: Any) -> Any:
        if _PERSONAL_KEY.search(key):
            return REDACTED
        if isinstance(value, str) and (key in _BLOB_KEYS or _BLOB.search(value)):
            return REDACTED_BLOB
        if key in _ID_KEYS and isinstance(value, (str, int)) and str(value).isdigit():
            fake = self._fake_digits(str(value))
            return int(fake) if isinstance(value, int) else fake
        if key in _LABEL_KEYS and isinstance(value, str):
            return self._label(_LABEL_KEYS[key], value)
        if key == "skuAttrs" and isinstance(value, list):  # [{"name": "Color", "text": <what was bought>}]
            return [
                {**attr, "text": self._label("Option", str(attr.get("text")))} if isinstance(attr, dict) else attr
                for attr in value
            ]
        if isinstance(value, str) and _IMAGE_URL.search(value):
            return self._label("img", value, "https://example.invalid/img/{}.jpg")
        if isinstance(value, str) and _URL.match(value):  # links carry order, item and seller ids
            return self._label("url", value, "https://example.invalid/url/{}")
        return self.redact(value, key)

    def _key(self, key: str) -> str:
        """Ids inside key names (`pc_om_list_order_<orderId>`) get the same fakes as the values, never zeros."""
        return _KEY_DIGITS.sub(lambda m: self._fake_digits(m[0]), key)

    def _text(self, text: str) -> str:
        return _IN_TEXT.sub(self._replace_in_text, text)

    def _replace_in_text(self, m: re.Match[str]) -> str:
        real = m[0]
        if m["s10"]:
            return real[:2] + self._fake_digits(real[2:11], real) + real[11:]
        if m["prefixed"]:
            prefix = real.rstrip("0123456789")
            return prefix + self._fake_digits(real[len(prefix) :], real)
        if m["ttn"]:
            return "20" + self._fake_digits(real[2:], real)
        if m["long"]:
            return self._fake_digits(real)
        return "0" * len(real)

    def _fake_digits(self, digits: str, real: str | None = None) -> str:
        """A fake of the same length for `digits`, remembered under the whole real value."""
        whole = real or digits
        if whole not in self._fakes:
            length = len(digits)
            while True:
                self._counters["digits"] += 1
                fake = str(9 * 10 ** (length - 1) + self._counters["digits"])[:length]
                if fake != digits:
                    break
            self._fakes[whole] = fake
        return self._fakes[whole]

    def _label(self, kind: str, real: str, template: str | None = None) -> str:
        if (kind, real) not in self._labels:
            self._counters[kind] += 1
            number = self._counters[kind]
            self._labels[(kind, real)] = template.format(number) if template else f"{kind} {number}"
        return self._labels[(kind, real)]
