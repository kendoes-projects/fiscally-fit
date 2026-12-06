"""Guards against things that only work on some operating systems."""
import re
from datetime import date
from pathlib import Path

from app.datefmt import md, wmd

APP = Path(__file__).resolve().parent.parent / "app"


def test_no_platform_specific_strftime():
    # %-d, %-m, %-I … are glibc/BSD extensions; Windows raises "Invalid format string".
    bad = [f"{p.name}:{n}" for p in APP.rglob("*.py")
           for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
           if re.search(r"%-[a-zA-Z]", line) and p.name != "datefmt.py"]
    assert not bad, f"Use app.datefmt instead of %-x formats: {bad}"


def test_date_labels():
    assert md(date(2026, 12, 5)) == "Dec 5"
    assert wmd(date(2026, 12, 5)) == "Sat Dec 5"
