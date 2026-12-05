"""Minimal SimpleFIN client (https://www.simplefin.org/protocol.html)."""
import base64
import time as _time
from datetime import UTC, date, datetime, time
from urllib.parse import urlsplit, urlunsplit

import httpx


class SimpleFINError(Exception):
    pass


def claim(setup_token: str, client: httpx.Client | None = None) -> str:
    """Exchange a one-time setup token for an Access URL."""
    token = setup_token.strip()
    try:
        claim_url = base64.b64decode(token + "=" * (-len(token) % 4)).decode().strip()
    except Exception as exc:  # noqa: BLE001
        raise SimpleFINError("That doesn't look like a SimpleFIN setup token.") from exc
    if not claim_url.startswith("https://"):
        raise SimpleFINError("That doesn't look like a SimpleFIN setup token.")
    client = client or httpx.Client(timeout=30)
    resp = client.post(claim_url, headers={"Content-Length": "0"})
    if resp.status_code == 403:
        raise SimpleFINError(
            "SimpleFIN refused the token. It may already have been used; "
            "if you didn't use it, your data may be at risk — disable it in SimpleFIN and make a new one."
        )
    resp.raise_for_status()
    access_url = resp.text.strip()
    if not access_url.startswith("https://"):
        raise SimpleFINError("SimpleFIN returned an unexpected response.")
    return access_url


def _split_access_url(access_url: str):
    parts = urlsplit(access_url)
    auth = (parts.username or "", parts.password or "")
    host = parts.hostname + (f":{parts.port}" if parts.port else "")
    base = urlunsplit((parts.scheme, host, parts.path.rstrip("/"), "", ""))
    return base, auth


def _ts(d: date) -> int:
    return int(datetime.combine(d, time.min, tzinfo=UTC).timestamp())


def _get(client: httpx.Client, url: str, params: dict, auth, tries: int = 4) -> httpx.Response:
    """GET that follows the Bridge's redirects (it sometimes answers 307 "ask again", even to the same address),
    keeping the credentials only for the same host, and waiting a little before asking again."""
    from urllib.parse import urljoin
    host = urlsplit(url).hostname
    for attempt in range(tries):
        resp = client.get(url, params=params, auth=auth, follow_redirects=False)
        if resp.status_code not in (301, 302, 303, 307, 308):
            return resp
        loc = resp.headers.get("location")
        if not loc:
            return resp
        nxt = urljoin(str(resp.request.url), loc)
        if urlsplit(nxt).hostname != host:
            raise SimpleFINError(f"SimpleFIN sent Fiscally Fit to a different server ({urlsplit(nxt).hostname}). Reconnect with a new setup token.")
        same = nxt.split("?")[0] == str(resp.request.url).split("?")[0]
        url, params = nxt, None  # the new address already carries the query
        if same:
            _time.sleep(2 * (attempt + 1))  # "try again": give the Bridge a moment
    raise SimpleFINError("SimpleFIN kept redirecting instead of answering. It's usually busy for a few minutes; Fiscally Fit will try again at the next sync.")


def fetch_accounts(access_url: str, start: date | None = None, end: date | None = None,
                   pending: bool = True, balances_only: bool = False,
                   client: httpx.Client | None = None) -> dict:
    base, auth = _split_access_url(access_url)
    params: dict = {"version": "2"}
    if start:
        params["start-date"] = _ts(start)
    if end:
        params["end-date"] = _ts(end)
    if pending:
        params["pending"] = 1
    if balances_only:
        params["balances-only"] = 1
    # The Bridge asks every bank for fresh data while we wait, so a slow bank can hold the answer for minutes.
    client = client or httpx.Client(timeout=httpx.Timeout(180, connect=20))
    for attempt in range(2):
        try:
            resp = _get(client, base + "/accounts", params, auth)
            break
        except httpx.TimeoutException:
            if attempt == 1:
                raise SimpleFINError("SimpleFIN took more than 3 minutes to answer (one of your banks was slow to refresh). "
                                     "Nothing was lost; Fiscally Fit tries again every hour this morning.") from None
            _time.sleep(15)
    if resp.status_code == 402:
        raise SimpleFINError("SimpleFIN says payment is required — check your SimpleFIN Bridge subscription.")
    if resp.status_code == 403:
        raise SimpleFINError("SimpleFIN rejected the saved credentials. Reconnect with a new setup token.")
    resp.raise_for_status()
    return resp.json()
