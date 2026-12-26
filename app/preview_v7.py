"""Isolated preview of Flow. No V6 startup, database access or stored session."""
from datetime import date
from itertools import product
import json
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field

from .cashflow_v7 import Occurrence, Snapshot, calculate_cashflow

UI = Path(__file__).with_name("v7_preview")
TODAY = date(2027, 1, 1)
END = date(2027, 1, 31)
# Stable order also used when generating the optional offline scenario table.
EVENTS = (
    ("joint", "Compte commun", "transfer", 2, -120000),
    ("second", "Compte secondaire", "transfer", 2, -15000),
    ("safety", "Livret A", "saving", 3, -30000),
    ("project", "Livret de projet", "saving", 3, -30000),
    ("housing", "Logement", "commitment", 10, -24000),
    ("tax", "Impôts", "commitment", 15, -11000),
    ("phone", "Téléphone", "commitment", 22, -4000),
    ("income", "Salaire", "salary", 28, 320000),
)
LIMIT = 99_999_999


class Scenario(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    opening: int = Field(default=340000, ge=-LIMIT, le=LIMIT)
    quality: Literal["ready", "stale", "gap"] = "ready"
    paid: list[str] = Field(default_factory=list, max_length=len(EVENTS))
    living: int = Field(default=0, ge=0, le=LIMIT)
    extra: int = Field(default=0, ge=0, le=LIMIT)


def project(state: Scenario) -> dict:
    paid = set(state.paid)
    if len(paid) != len(state.paid) or not paid.issubset({e[0] for e in EVENTS}):
        raise ValueError("Invalid payment selection")
    balance = state.opening - state.living - state.extra
    events = []
    for key, _, kind, day, cents in EVENTS:
        if key in paid:
            balance += cents
            events.append(Occurrence(key, 1, TODAY, cents, kind, "posted"))
        else:
            events.append(Occurrence(key, 1, TODAY.replace(day=day), cents, kind))
    if state.living:
        events.append(Occurrence("daily", 1, TODAY, -state.living, "variable", "posted"))
    if state.extra:
        events.append(Occurrence("purchase", 1, TODAY, -state.extra, "commitment", "posted"))
    s = Snapshot(account_id=1, as_of=TODAY, balance_cents=balance,
                 balance_as_of=date(2026, 12, 12) if state.quality == "stale" else TODAY,
                 reconciled=True, covered_until=TODAY if state.quality == "gap" else END,
                 reserve_cents=30000, daily_cents=1500, occurrences=tuple(events))
    result = calculate_cashflow(s)
    p = result.projection
    if not p:
        return {"status": result.status}
    return {
        "status": result.status, "balance": balance, "reserve": s.reserve_cents,
        "due": p.reserved_outflows_cents, "remaining": p.remaining_cents,
        "daily": p.daily_budget_cents, "living": p.living_cents,
        "extra": p.extra_purchase_cents, "margin": p.margin_cents,
        "closing": p.month_end_cents, "without": p.month_end_without_credits_cents,
        "low": p.low_cents, "lowDay": p.low_on.day,
        "overdraft": p.first_overdraft.day if p.first_overdraft else None,
        "below": p.first_below_reserve.day if p.first_below_reserve else None,
        "curve": [d.closing_cents for d in p.days],
        "before": [d.before_credit_cents for d in p.days],
    }


def offline_cases():
    # Keep one calculation engine. Offline controls select precomputed states.
    cases = {}
    for opening, living, extra, mask in product(
        (340000, 260000), (0, 1000), (0, 10000), range(1 << len(EVENTS))
    ):
        paid = [e[0] for i, e in enumerate(EVENTS) if mask & (1 << i)]
        state = Scenario(opening=opening, living=living, extra=extra, paid=paid)
        cases[f"{opening}/{living}/{extra}/{mask}"] = project(state)
    for quality in ("gap", "stale"):
        cases[quality] = project(Scenario(quality=quality))
    return cases


def render_page(offline=False):
    data = {"events": EVENTS, "initial": project(Scenario()),
            "cases": offline_cases() if offline else None}
    encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    return ((UI / "index.html").read_text(encoding="utf-8")
            .replace("/*FLOW_STYLE*/", (UI / "style.css").read_text(encoding="utf-8"))
            .replace("/*FLOW_SCRIPT*/", (UI / "ui.js").read_text(encoding="utf-8"))
            .replace("/*FLOW_DATA*/", encoded))


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def no_cache(request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = (
        "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
        "connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
    )
    return response


@app.get("/", response_class=HTMLResponse)
def preview():
    return render_page()


@app.post("/scenario")
def scenario(state: Scenario):
    try:
        return project(state)
    except ValueError:
        return Response(status_code=422)


if __name__ == "__main__":
    # Standalone example on stdout only. No server, file or database required at runtime.
    import sys
    sys.stdout.buffer.write(render_page(offline=True).encode("utf-8"))
