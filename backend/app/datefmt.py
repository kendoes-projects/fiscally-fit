"""Small date labels that work the same on every platform (strftime's %-d is Linux/macOS only)."""
from __future__ import annotations

from datetime import date


def md(d: date) -> str:
    """'Dec 5'"""
    return f"{d:%b} {d.day}"


def wmd(d: date) -> str:
    """'Sat Dec 5'"""
    return f"{d:%a %b} {d.day}"
