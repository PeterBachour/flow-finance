"""Read-only, single-account cash forecast over reconciled occurrences.

The caller supplies an observed balance including every posted movement exactly
once. Occurrence IDs identify individual payments, not merchants or series.
No inferred income, SQL, system clock or writes to the ledger.
"""
from __future__ import annotations

import calendar
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from .safe_to_spend import DEFAULT_HORIZON_DAYS, STALE_BALANCE_DAYS


@dataclass(frozen=True)
class Occurrence:
    source_id: str
    account_id: int
    on: date
    amount_cents: int  # Signed from the paying account's perspective.
    kind: Literal[
        "commitment", "transfer", "saving", "investment", "variable",
        "salary", "replacement", "exceptional", "refund",
    ]
    state: Literal["planned", "posted", "cancelled", "proposed"] = "planned"


@dataclass(frozen=True, kw_only=True)
class Snapshot:
    account_id: int
    as_of: date
    balance_as_of: date | None
    balance_cents: int
    reconciled: bool
    covered_until: date | None
    reserve_cents: int
    daily_cents: int
    occurrences: tuple[Occurrence, ...]


@dataclass(frozen=True)
class Day:
    on: date
    events: tuple[Occurrence, ...]
    outflows_cents: int
    living_cents: int
    credits_cents: int
    before_credit_cents: int
    closing_cents: int
    without_credits_cents: int


@dataclass(frozen=True)
class Projection:
    days: tuple[Day, ...]
    reserved_outflows_cents: int
    living_cents: int
    remaining_cents: int  # Signed before living expenses, after reserve.
    daily_budget_cents: int
    margin_cents: int  # Signed after living expenses.
    extra_purchase_cents: int
    month_end_cents: int
    month_end_without_credits_cents: int
    low_cents: int
    low_on: date
    first_overdraft: date | None
    first_below_reserve: date | None


@dataclass(frozen=True)
class Result:
    account_id: int
    as_of: date
    horizon_end: date
    status: str
    projection: Projection | None = None


def _validate(event: Occurrence) -> None:
    if type(event.account_id) is not int or event.account_id <= 0:
        raise ValueError("Invalid account ID")
    if not isinstance(event.source_id, str) or not event.source_id.strip():
        raise ValueError("Missing occurrence ID")
    if type(event.on) is not date or type(event.amount_cents) is not int or not event.amount_cents:
        raise ValueError("Expected a date and signed, nonzero integer cents")
    if event.state not in {"planned", "posted", "cancelled", "proposed"}:
        raise ValueError("Invalid occurrence state")
    if event.kind == "variable" and event.state == "planned":
        raise ValueError("Variable spending is already budgeted. Use commitment for extra bills.")
    if event.kind == "transfer":
        return  # Both directions are valid, on separate accounts.
    if event.kind in {"salary", "replacement", "exceptional", "refund"}:
        if event.amount_cents < 0:
            raise ValueError("Expected a credit")
    elif event.kind in {"commitment", "saving", "investment", "variable"}:
        if event.amount_cents > 0:
            raise ValueError("Expected a debit")
    else:
        raise ValueError("Unknown cash flow kind")


def _availability(s: Snapshot, end: date) -> str:
    if s.balance_as_of is None:
        return "missing_balance_date"
    age = (s.as_of - s.balance_as_of).days
    if age < 0:
        return "future_balance"
    if age > STALE_BALANCE_DAYS:
        return "stale_balance"
    if s.reconciled is not True:
        return "unreconciled"
    if s.covered_until is None or s.covered_until < end:
        return "incomplete_calendar"
    return "available"


def calculate_cashflow(s: Snapshot) -> Result:
    """Return no recommendation when evidence is missing or contradictory."""
    if type(s.account_id) is not int or s.account_id <= 0 or type(s.as_of) is not date:
        raise ValueError("Invalid account or reference date")
    if any(d is not None and type(d) is not date for d in (s.balance_as_of, s.covered_until)):
        raise ValueError("Invalid evidence date")
    if any(type(n) is not int for n in (s.balance_cents, s.reserve_cents, s.daily_cents)):
        raise ValueError("Integer cents required")
    if s.reserve_cents < 0 or s.daily_cents < 0:
        raise ValueError("Negative budget or reserve")

    today = s.as_of
    month_end = today.replace(day=calendar.monthrange(today.year, today.month)[1])
    end = max(month_end, today + timedelta(days=DEFAULT_HORIZON_DAYS - 1))
    by_id: dict[str, Occurrence] = {}
    for event in s.occurrences:
        _validate(event)
        if event.account_id != s.account_id:
            continue
        # A replay is harmless. Conflicting versions require reconciliation upstream.
        if by_id.setdefault(event.source_id, event) != event:
            return Result(s.account_id, today, end, "conflicting_occurrence")
        if event.state == "posted" and event.on > today:
            return Result(s.account_id, today, end, "future_posting")

    pending = [e for e in by_id.values() if e.state == "planned"]
    income_dates = [e.on for e in pending if e.kind in {"salary", "replacement"} and e.on >= today]
    if income_dates:
        end = max(end, min(income_dates))
    status = _availability(s, end)
    if status != "available":
        return Result(s.account_id, today, end, status)
    if (end - today).days >= 366:
        return Result(s.account_id, today, end, "horizon_too_long")

    scheduled: dict[date, list[Occurrence]] = defaultdict(list)
    for event in pending:
        # Keep overdue debits until reconciled. Never move a missed credit to today.
        if event.on <= end and not (event.on < today and event.amount_cents > 0):
            scheduled[max(today, event.on)].append(event)
    spent_today = -sum(
        e.amount_cents for e in by_id.values()
        if e.state == "posted" and e.kind == "variable" and e.on == today
    )

    balance = no_credit = low = s.balance_cents
    low_on = today
    overdraft = below = None
    days = []
    for offset in range((end - today).days + 1):
        on = today + timedelta(days=offset)
        events = tuple(sorted(scheduled[on], key=lambda e: (e.amount_cents > 0, e.source_id)))
        outflows = -sum(e.amount_cents for e in events if e.amount_cents < 0)
        credits = sum(e.amount_cents for e in events if e.amount_cents > 0)
        living = s.daily_cents if offset else max(0, s.daily_cents - spent_today)
        before = balance - outflows - living
        no_credit -= outflows + living
        if before < low:
            low, low_on = before, on
        if before < 0 and overdraft is None:
            overdraft = on
        if before < s.reserve_cents and below is None:
            below = on
        balance = before + credits
        days.append(Day(on, events, outflows, living, credits, before, balance, no_credit))

    reserved = sum(d.outflows_cents for d in days)
    living_total = sum(d.living_cents for d in days)
    remaining = s.balance_cents - reserved - s.reserve_cents
    margin = remaining - living_total
    closing = days[(month_end - today).days]
    projection = Projection(
        days=tuple(days), reserved_outflows_cents=reserved, living_cents=living_total,
        remaining_cents=remaining, daily_budget_cents=max(0, remaining) // len(days),
        margin_cents=margin, extra_purchase_cents=max(0, margin),
        month_end_cents=closing.closing_cents,
        month_end_without_credits_cents=closing.without_credits_cents,
        low_cents=low, low_on=low_on, first_overdraft=overdraft, first_below_reserve=below,
    )
    return Result(s.account_id, today, end, "available", projection)
