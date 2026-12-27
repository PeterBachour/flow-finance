"""Exercise the published loopback port of the isolated CI Compose service."""
import argparse
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx

from app.version import VERSION

ORIGIN = "http://127.0.0.1:8010"
NAME = "CI synthetic account"
BALANCE = 100_000


def check(response, status=200):
    if response.status_code != status:
        raise AssertionError(
            f"{response.request.method} {response.request.url.path}: "
            f"HTTP {response.status_code}, expected {status}"
        )
    return response


def verify_service(client):
    assert check(client.get("/api/health")).json() == {"status": "ok", "version": VERSION}
    check(client.get("/api/accounts"), 401)
    client.auth = ("flow", os.environ["FLOW_PASSWORD"])
    assert 'href="/legacy/"' in check(client.get("/")).text
    assert "v4-ui.js" in check(client.get("/legacy/")).text
    assert check(client.get("/manifest.webmanifest")).json()["scope"] == "/"
    assert VERSION in check(client.get("/sw.js")).text
    assert check(client.get("/api/accounts")).headers["cache-control"] == "no-store"
    print(f"HTTP {VERSION}: health, authentication, V7, legacy and PWA OK")


def seed(client):
    assert check(client.get("/api/accounts")).json() == []
    account = {"name": NAME}
    check(client.post("/api/accounts", json=account), 403)
    check(client.post("/api/accounts", headers={"Origin": "https://other.invalid"}, json=account), 403)
    assert check(client.get("/api/accounts")).json() == []
    client.headers["Origin"] = ORIGIN
    check(client.post("/api/update/check"), 403)
    key = check(client.post("/api/accounts", json=account), 201).json()["id"]
    check(client.post("/api/v7/projection-account", json={"account_id": key, "confirmed": True}))
    day = datetime.now(ZoneInfo("Europe/Paris")).date()
    payload = dict(account_id=key, daily_cents=1000, reconciled=True, calendar_verified=True,
                   covered_until=(day + timedelta(days=90)).isoformat())

    def projection(expected, **changes):
        result = check(client.post("/api/v7/projection", json={**payload, **changes})).json()
        assert result["status"] == expected, (expected, result["status"])

    projection("missing_balance_date")
    check(client.post("/api/v7/balance", json=dict(
        account_id=key, balance_cents=BALANCE, bank_date=day.isoformat(), bank_confirmed=True
    )))
    projection("unreconciled", reconciled=False)
    projection("incomplete_calendar", calendar_verified=False)
    projection("incomplete_calendar", covered_until=day.isoformat())
    projection("available")
    print("HTTP: rejected writes, synthetic balance and projection controls OK")


def verify_persistence(client):
    account, = check(client.get("/api/accounts")).json()
    assert account["name"] == NAME and account["current_balance_cents"] == BALANCE
    assert account["balance_as_of"] and account["include_in_safe_to_spend"] == 1
    dashboard = check(client.get("/api/v7/dashboard", params={"account_id": account["id"]})).json()
    assert dashboard["balance_cents"] == BALANCE
    print("HTTP: synthetic account, dated balance and dashboard survived recreation")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="seed the empty CI service")
    args = parser.parse_args()
    if not __debug__ or os.getenv("GITHUB_ACTIONS") != "true":
        parser.error("requires GitHub Actions and active Python assertions")
    with httpx.Client(base_url=ORIGIN, trust_env=False, timeout=10) as client:
        verify_service(client)
        if args.apply:
            seed(client)
        else:
            verify_persistence(client)
