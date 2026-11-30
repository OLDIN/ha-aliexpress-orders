"""Pre-commit hygiene check: no AliExpress cookie values and no real tracking numbers in git.

Usage (pre-commit passes the staged files): python3 tools/hygiene_check.py FILE...
Real tracking numbers go one per line into the git-ignored `.hygiene-deny` (`#` starts a comment).
Findings name the file, the line and the cookie name; a denied value itself is never printed.
A line with the marker `hygiene: allow` may hold a fake cookie value (hygiene tests, docs); denied values are always flagged.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

DENY_FILE = ".hygiene-deny"
ALLOW_MARKER = "hygiene: allow"

_COOKIE_NAMES = (
    r"_m_h5_tk_enc|_m_h5_tk|cookie2|x5sec|xman_us_t|xman_us_f|xman_t|xman_f|aep_usuc_f|_tb_token_"
    r"|sgcookie|intl_common_forever|havana_lgc2_\d+|ali_apache_id|acs_usuc_t"
)
# A cookie name right before "=" and a value of at least 8 characters: a pasted cookie, not a mention in code or docs
_COOKIE_VALUE = re.compile(rf"(?<![A-Za-z0-9_])({_COOKIE_NAMES})=[A-Za-z0-9%_.|-]{{8,}}")


def load_deny(path: Path) -> set[str]:
    """Values from the deny file, without comments and blank lines."""
    if not path.is_file():
        return set()
    values = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        value = line.split("#", 1)[0].strip()
        if value:
            values.add(value)
    return values


def check_files(paths: list[Path], deny: set[str]) -> list[tuple[Path, int, str]]:
    """Return (file, 1-based line, what matched) for every cookie value or denied value."""
    findings: list[tuple[Path, int, str]] = []
    for path in paths:
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            if ALLOW_MARKER not in line:  # the marker allows fake cookie values, never real numbers
                findings.extend((path, number, m.group(1)) for m in _COOKIE_VALUE.finditer(line))
            findings.extend((path, number, value) for value in sorted(deny) if value in line)
    return findings


def main(argv: list[str]) -> int:
    deny = load_deny(Path(DENY_FILE))
    findings = check_files([Path(arg) for arg in argv], deny)
    for path, number, what in findings:
        label = "a value from .hygiene-deny" if what in deny else f"a {what} cookie value"
        print(f"{path}:{number}: {label}")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
