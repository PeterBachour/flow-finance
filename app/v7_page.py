"""Shared view model for the example, replay and private local display."""
from __future__ import annotations

import json
from pathlib import Path

from .cashflow_v7 import Snapshot, calculate_cashflow

UI = Path(__file__).with_name("v7_preview")


def project_view(s: Snapshot) -> dict:
    result = calculate_cashflow(s)
    p = result.projection
    if not p:
        return {"status": result.status}

    def index(on):
        return (on - s.as_of).days + 1 if on else None

    month = [d for d in p.days if d.on.month == s.as_of.month and d.on.year == s.as_of.year]
    return {
        "status": result.status, "balance": s.balance_cents, "reserve": s.reserve_cents,
        "due": p.reserved_outflows_cents, "remaining": p.remaining_cents,
        "daily": p.daily_budget_cents, "living": p.living_cents,
        "extra": p.extra_purchase_cents, "margin": p.margin_cents,
        "closing": p.month_end_cents, "without": p.month_end_without_credits_cents,
        "low": p.low_cents, "lowDay": index(p.low_on),
        "overdraft": index(p.first_overdraft), "below": index(p.first_below_reserve),
        "monthDays": len(month), "monthDue": sum(d.outflows_cents for d in month),
        "monthLiving": sum(d.living_cents for d in month),
        "curve": [d.closing_cents for d in p.days],
        "before": [d.before_credit_cents for d in p.days],
    }


def render_html(data: dict) -> str:
    encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    page = (UI / "index.html").read_text(encoding="utf-8")
    if data.get("snapshot"):
        # No external dependencies or API calls in read-only views.
        page = page.replace("<title>Flow · Janvier 2027 · Démo V7</title>",
                            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
                            'script-src \'unsafe-inline\'; style-src \'unsafe-inline\'; '
                            'base-uri \'none\'; form-action \'none\'">'
                            '<title>Flow · Lecture seule · Données fictives</title>')
        if data["snapshot"].get("private"):
            page = page.replace("Lecture seule · Données fictives", "Lecture privée")
    return (page.replace("/*FLOW_STYLE*/", (UI / "style.css").read_text(encoding="utf-8"))
            .replace("/*FLOW_SCRIPT*/", (UI / "ui.js").read_text(encoding="utf-8"))
            .replace("/*FLOW_DATA*/", encoded))
