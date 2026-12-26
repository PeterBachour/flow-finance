"""Workshop 10 fixtures. No production database, clock or network."""
import sqlite3
import unittest
from dataclasses import replace
from datetime import date, timedelta
from random import Random

from app.cashflow_v7 import Occurrence, Snapshot, calculate_cashflow
from app.db import SCHEMA, _migrate_columns
from app.forecast_v6 import build_v6_daily_trajectory


START = date(2027, 1, 1)


def january():
    movements = (
        ("shared", 2, -120000, "transfer"),
        ("secondary", 2, -15000, "transfer"),
        ("safety", 3, -30000, "saving"),
        ("housing", 3, -30000, "saving"),
        ("flat", 10, -24000, "commitment"),
        ("tax", 15, -11000, "commitment"),
        ("phone", 22, -4000, "commitment"),
        ("pay", 28, 320000, "salary"),
    )
    return Snapshot(
        account_id=1, as_of=START, balance_as_of=START, balance_cents=340000,
        reconciled=True, covered_until=date(2027, 1, 31),
        reserve_cents=30000, daily_cents=1500,
        occurrences=tuple(
            Occurrence(key, 1, START.replace(day=day), amount, kind)
            for key, day, amount, kind in movements
        ),
    )


def post(s, key):
    """Model the bank posting and removal of the reservation as one snapshot."""
    event = next(e for e in s.occurrences if e.source_id == key)
    if event.state == "posted":
        return s
    return replace(
        s, balance_cents=s.balance_cents + event.amount_cents,
        occurrences=tuple(
            replace(e, state="posted", on=s.as_of) if e.source_id == key else e
            for e in s.occurrences
        ),
    )


class CashflowTests(unittest.TestCase):
    def setUp(self):
        self.s = january()

    def project(self, **changes):
        result = calculate_cashflow(replace(self.s, **changes))
        self.assertEqual(result.status, "available")
        return result.projection

    def test_f01_reference(self):
        p = self.project()
        self.assertEqual(len(p.days), 31)
        self.assertEqual(p.reserved_outflows_cents, 234000)
        self.assertEqual(p.remaining_cents, 76000)
        self.assertEqual(p.daily_budget_cents, 2451)
        self.assertEqual(p.living_cents, 46500)
        self.assertEqual(p.extra_purchase_cents, 29500)
        self.assertEqual(p.month_end_cents, 379500)
        self.assertEqual(p.month_end_without_credits_cents, 59500)
        self.assertEqual((p.low_cents, p.low_on), (64000, date(2027, 1, 28)))
        self.assertIsNone(p.first_overdraft)
        self.assertEqual({e.source_id for e in p.days[1].events}, {"shared", "secondary"})

    def test_f02_transfer_preserves_margin(self):
        booked = post(self.s, "shared")
        self.assertEqual(booked.balance_cents, 220000)
        p = calculate_cashflow(booked).projection
        self.assertEqual(p.reserved_outflows_cents, 114000)
        self.assertEqual(p.extra_purchase_cents, 29500)
        self.assertEqual(p.month_end_cents, 379500)

    def test_f03_extra_purchase_is_not_part_of_daily_allowance(self):
        booked = post(self.s, "shared")
        purchase = Occurrence("purchase", 1, START, -10000, "commitment", "posted")
        p = self.project(balance_cents=booked.balance_cents - 10000,
                         occurrences=booked.occurrences + (purchase,))
        self.assertEqual(p.extra_purchase_cents, 19500)
        self.assertEqual(self.project().extra_purchase_cents, 29500)

    def test_f04_only_excess_over_daily_budget_reduces_margin(self):
        for spent, expected in [(1000, 29500), (1500, 29500), (1501, 29499)]:
            event = Occurrence("food", 1, START, -spent, "variable", "posted")
            p = self.project(balance_cents=340000 - spent, occurrences=self.s.occurrences + (event,))
            self.assertEqual(p.extra_purchase_cents, expected)

    def test_f05_salary_posted_once(self):
        booked = post(self.s, "pay")
        p = calculate_cashflow(replace(booked, occurrences=booked.occurrences * 2)).projection
        self.assertEqual(p.month_end_cents, 379500)
        self.assertEqual(p.extra_purchase_cents, 349500)
        self.assertEqual(sum(d.credits_cents for d in p.days), 0)

    def test_f06_positive_closing_does_not_hide_midmonth_overdraft(self):
        p = self.project(balance_cents=260000)
        self.assertEqual(p.low_cents, -16000)
        # After the tax payment, 300 euros cover exactly 20 daily envelopes.
        self.assertEqual(p.days[19].closing_cents, 0)
        self.assertEqual(p.days[20].closing_cents, -1500)
        self.assertEqual(p.first_overdraft, date(2027, 1, 21))
        self.assertEqual(p.month_end_cents, 299500)
        self.assertEqual((p.extra_purchase_cents, p.margin_cents), (0, -50500))

    def test_f07_unreliable_inputs_have_no_amounts(self):
        self.project(balance_as_of=START - timedelta(days=7))
        for status, changes in [
            ("missing_balance_date", dict(balance_as_of=None)),
            ("stale_balance", dict(balance_as_of=START - timedelta(days=8))),
            ("future_balance", dict(balance_as_of=START + timedelta(days=1))),
            ("unreconciled", dict(reconciled=False)),
            ("incomplete_calendar", dict(covered_until=None)),
            ("incomplete_calendar", dict(covered_until=date(2027, 1, 30))),
        ]:
            with self.subTest(status=status):
                result = calculate_cashflow(replace(self.s, **changes))
                self.assertEqual(result.status, status)
                self.assertIsNone(result.projection)

    def test_scope_and_occurrence_identity(self):
        event = Occurrence("first", 1, START, -1400, "commitment")
        other = replace(event, account_id=2)
        twin = replace(event, source_id="second")
        p = self.project(occurrences=(event, event, other, twin))
        self.assertEqual(p.reserved_outflows_cents, 2800)
        self.assertEqual(len(p.days[0].events), 2)
        for conflict in [replace(event, amount_cents=-1500), replace(event, state="posted")]:
            result = calculate_cashflow(replace(self.s, occurrences=(event, conflict)))
            self.assertEqual(result.status, "conflicting_occurrence")
            self.assertIsNone(result.projection)

    def test_overdue_debits_stay_reserved_and_missed_credits_do_not_roll(self):
        yesterday = START - timedelta(days=1)
        events = (
            Occurrence("late", 1, yesterday, -5000, "commitment"),
            Occurrence("missed", 1, yesterday, 40000, "salary"),
            Occurrence("idea", 1, START, -10000, "saving", "proposed"),
            Occurrence("cancelled", 1, START, -20000, "transfer", "cancelled"),
            Occurrence("out", 1, date(2027, 2, 1), -1000, "commitment"),
        )
        p = self.project(occurrences=events)
        self.assertEqual(p.days[0].events, events[:1])
        self.assertEqual(p.month_end_cents, 288500)
        self.assertEqual(p.month_end_cents, p.month_end_without_credits_cents)

    def test_february_coverage_and_delayed_salary(self):
        start = date(2028, 2, 1)
        end = date(2028, 3, 5)
        events = (Occurrence("salary", 1, end, 100000, "replacement"),
                  Occurrence("loan", 1, end, -2000, "commitment"))
        s = replace(self.s, as_of=start, balance_as_of=start, covered_until=end,
                    occurrences=events, daily_cents=100)
        result = calculate_cashflow(s)
        self.assertEqual(result.horizon_end, end)
        self.assertEqual(len(result.projection.days), 34)
        self.assertEqual(result.projection.month_end_cents, 337100)
        self.assertEqual(result.projection.extra_purchase_cents, 304600)
        self.assertEqual(result.projection.days[-1].before_credit_cents, 334600)
        self.assertIsNone(calculate_cashflow(replace(s, covered_until=end - timedelta(days=1))).projection)

    def test_month_end_and_horizon_are_distinct_without_income(self):
        start = date(2027, 12, 31)
        p = self.project(as_of=start, balance_as_of=start, covered_until=date(2028, 1, 29),
                         occurrences=())
        self.assertEqual(len(p.days), 30)
        self.assertEqual(p.month_end_cents, 338500)
        self.assertEqual(p.days[-1].closing_cents, 295000)

    def test_refund_and_bonus_do_not_fund_a_purchase_today(self):
        events = (Occurrence("refund", 1, START, 9900, "refund"),
                  Occurrence("bonus", 1, START, 20000, "exceptional"))
        p = self.project(occurrences=events)
        self.assertEqual(p.month_end_cents, 323400)
        self.assertEqual(p.extra_purchase_cents, 263500)

    def test_invalid_money_and_direction(self):
        for value in (0.01, True, "100"):
            with self.assertRaises(ValueError):
                self.project(balance_cents=value)
        with self.assertRaises(ValueError):
            self.project(daily_cents=-1)
        with self.assertRaises(ValueError):
            self.project(occurrences=(Occurrence("bad", 1, START, 1, "saving"),))
        with self.assertRaises(ValueError):
            self.project(occurrences=(Occurrence("food", 1, START, -100, "variable"),))

    def test_future_posting_and_unbounded_horizon_are_blocked(self):
        future = replace(self.s.occurrences[0], state="posted")
        distant = replace(self.s.occurrences[-1], on=date(2029, 1, 1))
        for event, expected in [(future, "future_posting"), (distant, "horizon_too_long")]:
            result = calculate_cashflow(replace(self.s, occurrences=(event,), covered_until=distant.on))
            self.assertEqual(result.status, expected)
            self.assertIsNone(result.projection)

    def test_seeded_conservation_across_300_snapshots(self):
        rng = Random(635804)
        for _ in range(300):
            s = replace(self.s, balance_cents=rng.randrange(-5000, 900000),
                        daily_cents=rng.randrange(3500), reserve_cents=rng.randrange(90000))
            p = calculate_cashflow(s).projection
            booked = post(s, rng.choice(s.occurrences[:-1]).source_id)
            q = calculate_cashflow(booked).projection
            expected = s.balance_cents - 234000 - s.reserve_cents - 31 * s.daily_cents
            self.assertEqual(p.margin_cents, expected)
            self.assertEqual(q.margin_cents, expected)
            self.assertEqual(q.month_end_cents, p.month_end_cents)
            self.assertEqual(q.low_cents, min(d.before_credit_cents for d in q.days))


class LegacyComparisonTests(unittest.TestCase):
    """Replay the same inputs in SQLite for V6, then project the normalized V7 events."""

    def compare(self, s):
        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        conn.row_factory = sqlite3.Row
        conn.executescript(SCHEMA)
        _migrate_columns(conn)
        conn.execute("ALTER TABLE recurring_transactions ADD COLUMN detection_status TEXT")
        conn.execute("INSERT INTO accounts(id,name,current_balance_cents,balance_as_of,"
                     "include_in_safe_to_spend) VALUES(1,'Test',?,?,1)",
                     (s.balance_cents, s.balance_as_of.isoformat()))
        conn.execute("UPDATE settings SET value=? WHERE key='safety_reserve_cents'",
                     (str(s.reserve_cents),))
        for e in s.occurrences:
            if e.state == "planned":
                conn.execute("INSERT INTO planned_transactions(account_id,due_date,amount_cents,"
                             "label,kind,certainty) VALUES(?,?,?,?,?,'confirmed')",
                             (e.account_id, e.on.isoformat(), e.amount_cents, e.source_id, e.kind))
        conn.commit()
        conn.execute("PRAGMA query_only=ON")
        v6 = build_v6_daily_trajectory(conn, as_of=s.as_of, horizon_days=30, stale_reference_date=s.as_of)
        return v6, calculate_cashflow(s)

    def test_reference_separates_v6_components_from_v7_budget(self):
        v6, v7 = self.compare(january())
        self.assertEqual(v6["safe_to_spend"]["total_cents"], 271000)
        self.assertEqual(v7.projection.remaining_cents, 76000)
        self.assertEqual(v7.projection.extra_purchase_cents, 29500)
        self.assertEqual(v6["scenarios"]["engaged"]["closing_balance_cents"], 426000)
        self.assertEqual(v7.projection.month_end_cents, 379500)

    def test_same_day_credit_masks_v6_intraday_overdraft(self):
        on = date(2027, 1, 10)
        s = replace(january(), balance_cents=10000, daily_cents=0, reserve_cents=0,
                    occurrences=(Occurrence("salary", 1, on, 30000, "salary"),
                                 Occurrence("bill", 1, on, -16000, "commitment")))
        v6, v7 = self.compare(s)
        old = v6["scenarios"]["engaged"]
        self.assertEqual(old["closing_balance_cents"], v7.projection.month_end_cents)
        self.assertEqual(old["low_point"]["balance_cents"], 10000)
        self.assertEqual(v7.projection.low_cents, -6000)
        self.assertEqual(v7.projection.first_overdraft, on)

    def test_compare_after_posting_transfer_salary_and_spending(self):
        s = january()
        shared = post(s, "shared")
        salary = post(s, "pay")
        extra = replace(s, balance_cents=330000, occurrences=s.occurrences + (
            Occurrence("purchase", 1, START, -10000, "commitment", "posted"),
        ))
        food = replace(s, balance_cents=339000, occurrences=s.occurrences + (
            Occurrence("food", 1, START, -1000, "variable", "posted"),
        ))
        for snapshot, legacy_total, remaining, closing in [
            (shared, 151000, 76000, 379500),
            (extra, 261000, 66000, 369500),
            (food, 270000, 75000, 379500),
            (salary, 591000, 396000, 379500),
            (replace(s, balance_cents=260000), 191000, -4000, 299500),
        ]:
            with self.subTest(balance=snapshot.balance_cents):
                v6, v7 = self.compare(snapshot)
                self.assertEqual(v6["safe_to_spend"]["total_cents"], legacy_total)
                self.assertEqual(v7.projection.remaining_cents, remaining)
                self.assertEqual(v7.projection.month_end_cents, closing)

    def test_both_versions_withhold_stale_recommendations(self):
        v6, v7 = self.compare(replace(january(), balance_as_of=START - timedelta(days=8)))
        self.assertIsNone(v6["safe_to_spend"]["total_cents"])
        self.assertEqual(v7.status, "stale_balance")
        self.assertIsNone(v7.projection)
