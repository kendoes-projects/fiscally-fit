"""Every page's data loads for both people, and nothing answers with a server error."""
import pytest


def _get_paths(app):
    return sorted(p for p, ops in app.openapi()["paths"].items() if "get" in ops and "{" not in p)


@pytest.mark.parametrize("who", ["client", "client_sam"])
def test_every_get_endpoint(app, request, who):
    c = request.getfixturevalue(who)
    bad = []
    for p in _get_paths(app):
        for params in ({}, {"book": "personal"}, {"book": "house"}):
            r = c.get(p, params=params)
            if r.status_code >= 500:
                bad.append((p, params, r.status_code, r.text[:200]))
            if r.status_code < 400:
                break
    assert not bad


def test_health_and_headers(client):
    r = client.get("/api/health")
    assert r.json() == {"ok": True}
    h = r.headers
    assert "frame-ancestors 'none'" in h["content-security-policy"]
    assert h["x-frame-options"] == "DENY" and h["x-content-type-options"] == "nosniff"
    assert h["cache-control"] == "no-store"


def test_signed_out_gets_401(app):
    from fastapi.testclient import TestClient
    with TestClient(app) as anon:
        assert anon.get("/api/accounts").status_code == 401
        assert anon.get("/api/auth/status").json()["logged_in"] is False


def test_dashboard_numbers(client):
    s = client.get("/api/stats", params={"book": "personal", "period": "month"}).json()
    assert s["income"] > 0 and s["spending"] > 0
    nw = client.get("/api/networth").json()
    assert nw["loans"] < 0 and nw["investments"] > 0 and len(nw["series"]) > 1
    card = next(a for a in client.get("/api/accounts").json() if a["name"].startswith("Rewards Card"))
    assert card["balance"] < 0
