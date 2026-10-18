"""Repository hygiene: source files are valid UTF-8 without encoding damage."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
# UTF-8 text that was decoded as cp1252 and saved again: a superscript two becomes
# capital A-circumflex plus the original byte, an en dash becomes a-circumflex plus the euro sign.
# Built from code points so this file does not contain the pattern it looks for.
A_TILDE, A_CIRC, a_circ, EURO = chr(0xC3), chr(0xC2), chr(0xE2), chr(0x20AC)
MOJIBAKE = re.compile(f"[{A_TILDE}{A_CIRC}][{chr(0x80)}-{chr(0xBF)}]|{a_circ}{EURO}")
SOURCES = sorted(
    p
    for folder in ("src", "experiments", "tests", "web/src")
    for p in (ROOT / folder).rglob("*")
    if p.suffix in {".py", ".ts", ".tsx", ".css"}
)


@pytest.mark.parametrize("path", SOURCES, ids=lambda p: str(p.relative_to(ROOT)))
def test_no_encoding_damage(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    bad = [n for n, line in enumerate(text.splitlines(), 1) if MOJIBAKE.search(line)]
    assert not bad, f"mojibake on lines {bad}"
