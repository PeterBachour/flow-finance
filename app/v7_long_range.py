"""Explicit monthly cash scenario. No ledger, no estimated entitlement or credit price."""
from dataclasses import dataclass
from datetime import date

KINDS = {"salary", "replacement", "exceptional", "fixed", "living", "rent",
         "mortgage", "purchase", "saving", "investment", "transfer", "refund"}
CREDITS = {"salary", "replacement", "exceptional", "refund"}
DEBITS = KINDS - CREDITS - {"transfer"}


def month_index(value: date) -> int:
    if type(value) is not date or value.day != 1:
        raise ValueError("month_start_required")
    return value.year * 12 + value.month - 1


def index_month(index: int) -> date:
    year, m = divmod(index, 12)
    return date(year, m + 1, 1)


@dataclass(frozen=True)
class MonthlyFlow:
    id: str
    label: str
    kind: str
    amount_cents: int
    start: date
    end: date


def project_months(start: date, months: int, opening_cents: int, reserve_cents: int,
                   flows: tuple[MonthlyFlow, ...]) -> dict:
    first = month_index(start)
    if type(months) is not int or not 1 <= months <= 36:
        raise ValueError("invalid_horizon")
    if type(opening_cents) is not int or type(reserve_cents) is not int or reserve_cents < 0:
        raise ValueError("invalid_balance_or_reserve")
    last = first + months - 1
    index_month(last)  # validate that the final month is representable
    ids = set()
    normalized = []
    for flow in flows:
        if not flow.id or flow.id in ids or not flow.label.strip():
            raise ValueError("invalid_or_duplicate_flow_id")
        ids.add(flow.id)
        begin, end = month_index(flow.start), month_index(flow.end)
        amount = flow.amount_cents
        if begin > end or begin < first or end > last:
            raise ValueError("flow_outside_horizon")
        if type(amount) is not int or not amount or flow.kind not in KINDS:
            raise ValueError("invalid_flow")
        if (flow.kind in CREDITS and amount < 0) or (flow.kind in DEBITS and amount > 0):
            raise ValueError("wrong_flow_sign")
        normalized.append((flow, begin, end))
    balance = opening_cents
    points = []
    for index in range(first, last + 1):
        active = [flow for flow, begin, end in normalized if begin <= index <= end]
        income = sum(flow.amount_cents for flow in active if flow.amount_cents > 0)
        outflows = -sum(flow.amount_cents for flow in active if flow.amount_cents < 0)
        before_credits = balance - outflows
        closing = before_credits + income
        # A conservative monthly envelope; actual dates may yield a different minimum.
        by_kind = {kind: sum(f.amount_cents for f in active if f.kind == kind)
                   for kind in sorted({f.kind for f in active})}
        points.append({"month": index_month(index).isoformat(), "opening_cents": balance,
                       "income_cents": income, "outflows_cents": outflows,
                       "before_credits_cents": before_credits, "closing_cents": closing,
                       "closing_after_reserve_cents": closing-reserve_cents, "by_kind_cents": by_kind,
                       "flow_ids": [flow.id for flow in active]})
        balance = closing
    low = min(points, key=lambda p:p["before_credits_cents"])
    def first_below(limit):
        return next((p["month"] for p in points if p["before_credits_cents"] < limit), None)
    return {"status": "scenario", "confidence": "explicit_assumptions_only",
            "assumptions": ["monthly_granularity", "all_debits_before_credits",
                            "no_automatic_income_or_credit_rates", "no_ledger_writes"],
            "reserve_cents": reserve_cents, "closing_cents": balance, "points": points,
            "minimum_before_credits_cents": low["before_credits_cents"], "minimum_month": low["month"],
            "first_overdraft_month": first_below(0), "first_below_reserve_month": first_below(reserve_cents)}
