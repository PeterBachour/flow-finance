"""Read-only V6 -> V7 comparison. No schema initialization, writes or label export."""
from __future__ import annotations

import calendar
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

from .cashflow_v7 import Occurrence, Snapshot, calculate_cashflow
from .commitment_engine import _status_for
from .financial_engine_v2 import VALID_RECURRING_STATUSES, _same_commitment
from .forecast import PlannedEvent, STRUCTURING_INCOME_KINDS
from .forecast_v6 import build_v6_daily_trajectory
from .safe_to_spend import _recurring_dates, _table_exists, calculate_safe_to_spend
from .spending_classification import classify_outflow, normalize


class ReviewRequired(Exception):
    """Machine-readable reason and technical row IDs only."""


def _date(value):
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("Non-canonical date")
    return parsed


def _kind(row):
    kind = row["kind"]
    if row["amount_cents"] > 0:
        if kind in STRUCTURING_INCOME_KINDS:
            return "salary"
        if kind in {"replacement", "refund", "transfer", "exceptional"}:
            return kind
        if kind == "income":
            return "exceptional"  # No recurring salary inferred from generic inflows.
        raise ReviewRequired("unknown_credit_kind", row["id"])
    category = row["category"] if "category" in row.keys() else None
    if category in {"Épargne", "Investissement", "Transfert interne"}:
        return {"Épargne": "saving", "Investissement": "investment",
                "Transfert interne": "transfer"}[category]
    if kind not in {"commitment", "saving", "investment", "transfer"}:
        raise ReviewRequired("unknown_debit_kind", row["id"])
    return kind


def _plans(conn, account_id, today):
    events, linked = [], set()
    for r in conn.execute("""
        SELECT p.id,p.due_date,p.amount_cents,p.label,p.kind,p.status,
               m.transaction_id,t.account_id AS paid_account,t.status AS paid_status,
               t.booking_date,t.amount_cents AS paid_amount
        FROM planned_transactions p
        LEFT JOIN planned_transaction_matches m ON m.planned_transaction_id=p.id
        LEFT JOIN transactions t ON t.id=m.transaction_id
        WHERE p.account_id=? AND p.status IN ('planned','matched') ORDER BY p.id
    """, (account_id,)):
        if r["transaction_id"] is not None or r["status"] == "matched":
            if (r["paid_account"] != account_id or r["paid_status"] != "confirmed"
                    or _date(r["booking_date"]) > today
                    or r["paid_amount"] * r["amount_cents"] <= 0):
                raise ReviewRequired("invalid_payment_link", r["id"])
            linked.add(r["transaction_id"])
            continue  # The observed balance already includes the actual amount.
        event = Occurrence(f"planned:{r['id']}", account_id, _date(r["due_date"]),
                           r["amount_cents"], _kind(r))
        events.append((event, r["label"]))
    return events, linked


def _recurrences(conn, account_id, today, *, manual=None):
    events, labels = [], set()
    for r in conn.execute("""
        SELECT * FROM recurring_transactions WHERE account_id=? AND is_active=1 ORDER BY id
    """, (account_id,)):
        if manual is not None and r["id"] == manual[0]:
            if ((r["detection_status"] or "").lower() != "manual"
                    or r["frequency"] != "monthly" or r["amount_cents"] >= 0
                    or (r["source_type"] or "").lower() in {"history", "auto", "detected"}
                    or r["validation_status"] not in VALID_RECURRING_STATUSES):
                raise ReviewRequired("manual_review_unavailable")
            if manual[1] is None:
                continue
            r = dict(r, detection_status="accepted", next_occurrence=manual[1].isoformat())
        status, _ = _status_for(r, today)
        if status == "rejected":
            continue
        if status != "confirmed" or r["validation_status"] not in VALID_RECURRING_STATUSES:
            if r["amount_cents"] < 0:
                raise ReviewRequired("unverified_recurrence", r["id"])
            continue
        if r["amount_cents"] > 0 and r["certainty"] != "confirmed":
            continue  # An inferred salary is not evidence of future employment.
        day = r["usual_day"] or r["day_of_month"]
        frequency = r["frequency"]
        if not 1 <= day <= 31 or frequency not in {"weekly", "monthly", "quarterly", "yearly"}:
            raise ReviewRequired("invalid_recurrence", r["id"])
        explicit = r["next_occurrence"] or r["next_expected_date"]
        if not explicit and frequency != "monthly":
            raise ReviewRequired("missing_anchor", r["id"])
        first = (_date(explicit) if explicit else
                 today.replace(day=min(day, calendar.monthrange(today.year, today.month)[1])))
        if r["amount_cents"] < 0:
            labels.add(normalize(r["label"]))
        # Include the current month's outstanding obligations, even if overdue.
        for on in _recurring_dates(first, day, frequency, today.replace(day=1),
                                   today + timedelta(days=365)):
            event = Occurrence(f"recurring:{r['id']}:{on}", account_id, on,
                               r["amount_cents"], _kind(r))
            events.append((event, r["label"]))
    return events, labels


def _cycle(conn, account_id, today, end):
    setting = conn.execute("SELECT value FROM settings WHERE key='safety_reserve_cents'").fetchone()
    if setting is None:
        raise ReviewRequired("missing_reserve")
    reserve = int(setting[0])
    events = []
    if not _table_exists(conn, "cycle_reserves"):
        return reserve, events
    safety = 0
    for r in conn.execute("""
        SELECT * FROM cycle_reserves WHERE status='active' AND source_status='confirmed'
          AND cycle_month BETWEEN ? AND ? ORDER BY id
    """, (today.strftime("%Y-%m"), end.strftime("%Y-%m"))):
        if "account_id" in r.keys() and r["account_id"] not in (None, account_id):
            raise ReviewRequired("unscoped_cycle", r["id"])
        month = _date(r["cycle_month"] + "-01")
        if type(r["amount_cents"]) is not int or r["amount_cents"] < 0:
            raise ReviewRequired("invalid_cycle", r["id"])
        if r["kind"] == "safety_reserve":
            if month == today.replace(day=1):
                safety += r["amount_cents"]
            elif r["amount_cents"]:
                raise ReviewRequired("reserve_change", r["id"])
        elif r["kind"] == "planned_commitment":
            if r["amount_cents"]:
                event = Occurrence(f"cycle:{r['id']}", account_id, max(month, today),
                                   -r["amount_cents"], "commitment")
                events.append((event, r["label"]))
        else:
            raise ReviewRequired("unknown_cycle_kind", r["id"])
    return safety or reserve, events


def _similar(left, right):
    a, la = left
    b, lb = right
    # A cycle amount has no day. Compare against the entire calendar month.
    on = a.on
    if a.source_id.startswith("cycle:") or b.source_id.startswith("cycle:"):
        if (a.on.year, a.on.month) != (b.on.year, b.on.month):
            return False
        on = b.on
    return _same_commitment(PlannedEvent(on, a.amount_cents, la),
                            PlannedEvent(b.on, b.amount_cents, lb))


def _posted(conn, account_id, today, items, linked, labels):
    """Never infer a confirmed match from text or an amount alone."""
    start = min([today.replace(day=1)] + [e.on for e, _ in items]) - timedelta(days=7)
    posted = []
    for r in conn.execute("""
        SELECT * FROM transactions WHERE account_id=? AND booking_date BETWEEN ? AND ?
          AND status='confirmed' ORDER BY booking_date,id
    """, (account_id, start.isoformat(), today.isoformat())):
        on = _date(r["booking_date"])
        record = Occurrence(f"posted:{r['id']}", account_id, on, r["amount_cents"],
                            "transfer", "posted")
        for item in items:
            if _similar(item, (record, r["label"])):
                raise ReviewRequired("possible_payment", item[0].source_id, record.source_id)
        if (on == today and r["amount_cents"] < 0 and r["id"] not in linked
                and not r["exclude_from_analytics"]
                and classify_outflow(r, labels) == "variable"):
            posted.append(replace(record, kind="variable"))
    return posted


def _check_planned_duplicates(items, distinct_plans):
    """Review identical cash flows even when the category or database ID differs."""
    groups = {}
    for event, label in items:
        key = (event.account_id, event.on, event.amount_cents, normalize(label))
        groups.setdefault(key, []).append(event.source_id)
    # _plans returns planned:<id> in ascending row ID order.
    pending = {tuple(ids): None for ids in groups.values() if len(ids) > 1}
    for group in distinct_plans:
        if not isinstance(group, (list, tuple)) or any(type(i) is not int for i in group):
            raise ReviewRequired("invalid_distinct_plans")
        ids = tuple(f"planned:{i}" for i in sorted(group))
        if ids not in pending:
            raise ReviewRequired("invalid_distinct_plans")
        del pending[ids]
    if pending:
        raise ReviewRequired("possible_duplicate_plan", *next(iter(pending)))


def _snapshot(conn, *, account_id, as_of, daily_cents, reconciled, covered_until, distinct_plans,
              observation=None, manual=None):
    accounts = conn.execute("""
        SELECT id,current_balance_cents,balance_as_of,currency FROM accounts
        WHERE is_active=1 AND include_in_safe_to_spend=1
    """).fetchall()
    # V6 safety reserves are global. Never allocate them silently across accounts.
    if len(accounts) != 1 or accounts[0]["id"] != account_id:
        raise ReviewRequired("account_scope")
    account = accounts[0]
    if conn.execute("SELECT 1 FROM transactions WHERE account_id=? AND status='confirmed' AND booking_date>? LIMIT 1", (account_id, as_of.isoformat())).fetchone():
        raise ReviewRequired("future_posting")
    if account["currency"] != "EUR":
        raise ReviewRequired("unsupported_currency")
    s = Snapshot(
        account_id=account_id, as_of=as_of, balance_cents=account["current_balance_cents"],
        balance_as_of=_date(account["balance_as_of"]) if account["balance_as_of"] else None,
        reconciled=reconciled, covered_until=covered_until, reserve_cents=0,
        daily_cents=daily_cents, occurrences=(),
    )
    if observation is not None:
        if observation[0] != as_of or (s.balance_as_of and s.balance_as_of > as_of):
            raise ReviewRequired("observation_date_mismatch")
        s = replace(s, balance_as_of=as_of, balance_cents=observation[1])
    plans, linked = _plans(conn, account_id, as_of)
    recurring, labels = _recurrences(conn, account_id, as_of, manual=manual)
    # Let the core choose the horizon, including the next dated replacement income.
    probe = calculate_cashflow(replace(s, occurrences=tuple(e for e, _ in plans + recurring)))
    if not probe.projection:
        raise ReviewRequired(probe.status)
    end = probe.horizon_end
    reserve, cycles = _cycle(conn, account_id, as_of, end)
    items = [(e, label) for e, label in plans if e.on <= end and
             (e.amount_cents < 0 or e.on >= as_of)]
    _check_planned_duplicates(items, distinct_plans)
    for event, label in recurring + cycles:
        if event.on > end or (event.amount_cents > 0 and event.on < as_of):
            continue
        for other in items:
            if _similar((event, label), other):
                raise ReviewRequired("overlapping_sources", event.source_id, other[0].source_id)
        items.append((event, label))
    posted = _posted(conn, account_id, as_of, items, linked, labels)
    return replace(s, reserve_cents=reserve, occurrences=tuple(e for e, _ in items) + tuple(posted))


def _closing_bridge(projection, legacy_days):
    """Signed components of the month-end change, including today's envelope."""
    events = [e for day in legacy_days for e in day["events"]]
    new_days = projection.days[:len(legacy_days)]
    return {
        "credits": (sum(d.credits_cents for d in new_days)
                    - sum(max(0, e["amount_cents"]) for e in events)),
        "debits": (sum(max(0, -e["amount_cents"]) for e in events)
                   - sum(d.outflows_cents for d in new_days)),
        "living": (-sum(d["variable_delta_cents"] for d in legacy_days)
                   - sum(d.living_cents for d in new_days)),
    }


def _check_deltas(conn, snapshot, projection, old, bridge):
    """Rebuild cash paths from the event lists, independently of daily totals."""
    today, opening = snapshot.as_of, snapshot.balance_cents
    days = projection.days
    end = days[-1].on
    legacy = old["scenarios"]["realistic"]
    timeline = legacy["timeline"]
    if (len(timeline) != len(days) or legacy["opening_balance_cents"] != opening
            or len(days) != (end - today).days + 1):
        raise ReviewRequired("inconsistent_horizon")

    debits = Counter()
    month_debits = Counter()
    flows = defaultdict(list)
    spent = 0
    for event in snapshot.occurrences:
        if event.state == "posted" and event.kind == "variable" and event.on == today:
            spent -= event.amount_cents
        if event.state != "planned" or event.on > end:
            continue
        if event.on < today and event.amount_cents > 0:
            continue
        due = max(today, event.on)
        flows[due].append(event.amount_cents)
        if event.amount_cents < 0:
            source = event.source_id.split(":")[0]
            if source not in {"cycle", "recurring", "planned"}:
                raise ReviewRequired("unknown_debit_source")
            bucket = "recurring" if source == "recurring" else "planned_and_cycle"
            debits[bucket] -= event.amount_cents
            if (due.year, due.month) == (today.year, today.month):
                month_debits[source] += event.amount_cents

    base = calculate_safe_to_spend(conn, as_of=today, stale_reference_date=today,
                                   horizon_days=len(days) - 1)
    protection = base.safety_reserve_cents + base.goal_contributions_cents
    raw = opening - base.planned_commitments_cents - base.recurring_commitments_cents - protection
    remaining = {
        "planned_and_cycle": base.planned_commitments_cents - debits["planned_and_cycle"],
        "recurring": base.recurring_commitments_cents - debits["recurring"],
        "reserves": protection - snapshot.reserve_cents,
        "zero_floor": min(raw, 0),
    }
    total = old["safe_to_spend"]["total_cents"]
    if max(raw, 0) != total or sum(remaining.values()) != projection.remaining_cents - total:
        raise ReviewRequired("unexplained_remaining_delta")

    # Change one rule at a time: calendar, living budget, then intraday order.
    original = calendar_only = current = opening
    original_low = calendar_low = close_low = intraday_low = opening
    for i, (day, prior) in enumerate(zip(days, timeline)):
        on = today + timedelta(days=i)
        if day.on != on or prior["date"] != on.isoformat():
            raise ReviewRequired("inconsistent_horizon")
        for event in prior["events"]:
            if event["amount_cents"] < 0 and (on.year, on.month) == (today.year, today.month):
                source = event["source"]
                if source not in {"planned", "recurring", "cycle_reserve"}:
                    raise ReviewRequired("unknown_debit_source")
                month_debits["cycle" if source == "cycle_reserve" else source] -= event["amount_cents"]
        old_cost = legacy["variable_daily_cents"] if i else 0
        cost = snapshot.daily_cents if i else max(0, snapshot.daily_cents - spent)
        original += sum(e["amount_cents"] for e in prior["events"]) - old_cost
        calendar_only += sum(flows[on]) - old_cost
        before = current + sum(v for v in flows[on] if v < 0) - cost
        current += sum(flows[on]) - cost
        if (original != prior["balance_cents"] or current != day.closing_cents
                or before != day.before_credit_cents):
            raise ReviewRequired("unexplained_daily_balance")
        original_low = min(original_low, original)
        calendar_low = min(calendar_low, calendar_only)
        close_low = min(close_low, current)
        intraday_low = min(intraday_low, before)

    if original_low != legacy["low_point"]["balance_cents"] or intraday_low != projection.low_cents:
        raise ReviewRequired("unexplained_low_delta")
    if sum(month_debits.values()) != bridge["debits"]:
        raise ReviewRequired("unexplained_debit_delta")
    return {
        "remaining": remaining,
        "low": {"scheduled_flows": calendar_low - original_low,
                "living": close_low - calendar_low, "intraday": intraday_low - close_low},
        "month_end_debits": dict(month_debits),
    }


def _compare(conn, snapshot):
    result = calculate_cashflow(snapshot)
    p = result.projection
    if p is None:
        raise ReviewRequired(result.status)
    today = snapshot.as_of
    breakdown = Counter()
    sources = []
    for d in p.days:
        for event in d.events:
            sources.append({"source": event.source_id, "on": d.on.isoformat(),
                            "kind": event.kind, "amount_cents": event.amount_cents})
            if event.amount_cents < 0:
                breakdown[event.kind] -= event.amount_cents
    report = {
        "status": "available", "as_of": today.isoformat(), "account_id": snapshot.account_id,
        "balance_as_of": snapshot.balance_as_of.isoformat(),
        "covered_until": snapshot.covered_until.isoformat(),
        "assumptions": {
            "reconciliation": "caller_attested", "calendar": "caller_attested",
            "credits": "conditional", "daily_cents": snapshot.daily_cents,
            "same_day_order": "debits_before_credits",
        },
        "variable_posting_ids": [e.source_id for e in snapshot.occurrences if e.state == "posted"],
        "horizon_end": result.horizon_end.isoformat(), "sources": sources,
        "v7": {
            "balance_cents": snapshot.balance_cents, "reserve_cents": snapshot.reserve_cents,
            "outflows_by_kind_cents": dict(breakdown),
            "remaining_cents": p.remaining_cents, "living_cents": p.living_cents,
            "daily_budget_cents": p.daily_budget_cents, "extra_purchase_cents": p.extra_purchase_cents,
            "margin_cents": p.margin_cents, "month_end_cents": p.month_end_cents,
            "month_end_without_credits_cents": p.month_end_without_credits_cents,
            "low_cents": p.low_cents, "low_on": p.low_on.isoformat(),
            "first_overdraft": p.first_overdraft.isoformat() if p.first_overdraft else None,
        },
    }
    # V6 selects commitments and variable spending across accounts.
    if conn.execute("""
        SELECT 1 FROM planned_transactions WHERE account_id<>? AND status='planned'
        UNION ALL SELECT 1 FROM recurring_transactions WHERE account_id<>? AND is_active=1
        UNION ALL SELECT 1 FROM transactions WHERE account_id<>? LIMIT 1
    """, (snapshot.account_id,) * 3).fetchone():
        report["comparison"] = "different_account_scope"
        return report
    old = build_v6_daily_trajectory(conn, as_of=today, stale_reference_date=today,
                                    horizon_days=(result.horizon_end - today).days)
    if not old["availability"]["available"]:
        report["comparison"] = "legacy_unavailable"
        return report
    old_total = old["safe_to_spend"]["total_cents"]
    realistic = old["scenarios"]["realistic"]
    low = realistic["low_point"]["balance_cents"]
    month_days = calendar.monthrange(today.year, today.month)[1] - today.day + 1
    legacy_days = realistic["timeline"][:month_days]
    month_end = legacy_days[-1]
    bridge = _closing_bridge(p, legacy_days)
    if sum(bridge.values()) != p.month_end_cents - month_end["balance_cents"]:
        raise ReviewRequired("unexplained_month_end_delta")
    report["delta_checks_cents"] = _check_deltas(conn, snapshot, p, old, bridge)
    report["month_end_bridge_cents"] = bridge
    report["comparison"] = "same_account_and_horizon"
    report["v6"] = {
        "total_cents": old_total, "realistic_low_cents": low,
        "month_end_cents": month_end["balance_cents"],
        "daily_variable_cents": realistic["variable_daily_cents"],
    }
    report["v7_minus_v6_cents"] = {
        "remaining_before_living_vs_clamped_total": p.remaining_cents - old_total,
        "low": p.low_cents - low,
        "month_end": p.month_end_cents - month_end["balance_cents"],
    }
    return report


def compare_database(path: Path, *, account_id: int, as_of: date, daily_cents: int,
                     reconciled: bool = False, covered_until: date | None = None,
                     distinct_plans: tuple[tuple[int, ...], ...] = (),
                     manual: tuple[int, date | None] | None = None) -> dict:
    """Compare one consistent read of an existing SQLite file, with explicit evidence."""
    uri = path.resolve(strict=True).as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=2)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only=ON")
        conn.execute("BEGIN")
        try:
            if manual is not None:
                rows = conn.execute("""SELECT id FROM recurring_transactions WHERE account_id=?
                    AND is_active=1 AND amount_cents<0 AND lower(detection_status)='manual'""",
                    (account_id,)).fetchall()
                if len(rows) != 1 or rows[0]["id"] != manual[0]:
                    raise ReviewRequired("manual_review_unavailable")
                if manual[1] is not None:
                    offset = (manual[1].year-as_of.year)*12 + manual[1].month-as_of.month
                    if offset not in (0,1):
                        raise ReviewRequired("invalid_manual_date")
            snapshot = _snapshot(conn, account_id=account_id, as_of=as_of,
                                 daily_cents=daily_cents, reconciled=reconciled,
                                 covered_until=covered_until, distinct_plans=distinct_plans, manual=manual)
            report = _compare(conn, snapshot)
            if manual is not None:
                report["assumptions"]["manual_recurrence_session_only"] = {"id": manual[0], "first_due": manual[1].isoformat() if manual[1] else None}
            if distinct_plans:
                report["assumptions"]["distinct_plans"] = [sorted(g) for g in distinct_plans]
            return report
        except ReviewRequired as exc:
            return {"status": exc.args[0], "review_ids": list(exc.args[1:])}
        except (ValueError, TypeError, IndexError, OverflowError, AttributeError):
            return {"status": "invalid_source_data"}
        except sqlite3.Error:
            return {"status": "sqlite_read_error"}
