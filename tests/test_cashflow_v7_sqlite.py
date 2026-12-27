"""Temporary synthetic files only. The reader never runs the schema builders."""
import json
import io
import sqlite3
import tempfile
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from pathlib import Path
from unittest.mock import patch

from app import cashflow_v7_sqlite as reader
from app.cashflow_v7_sqlite import compare_database
from app.db import SCHEMA, _migrate_columns
from app.v2_migrations import ensure_v2_schema
from app.v36_migrations import ensure_v36_schema
from maintenance.compare_cashflow_v7 import main
from maintenance import replay_cashflow_v7 as replay
from maintenance import local_cashflow_v7 as local
from maintenance import preview_cashflow_v7 as preview_ui


class SQLiteCashflowTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "étude #7.sqlite"
        self.db = sqlite3.connect(str(self.path))
        self.addCleanup(self.db.close)
        self.db.executescript(SCHEMA)
        _migrate_columns(self.db)
        ensure_v2_schema(self.db)
        ensure_v36_schema(self.db)
        self.db.executescript("""
            ALTER TABLE recurring_transactions ADD COLUMN usual_day INTEGER;
            ALTER TABLE recurring_transactions ADD COLUMN next_expected_date TEXT;
            ALTER TABLE recurring_transactions ADD COLUMN last_seen_date TEXT;
            ALTER TABLE recurring_transactions ADD COLUMN detection_status TEXT DEFAULT 'accepted';
            CREATE TABLE cycle_reserves (
                id INTEGER PRIMARY KEY, cycle_month TEXT, label TEXT, amount_cents INTEGER,
                kind TEXT, status TEXT DEFAULT 'active', source_status TEXT DEFAULT 'confirmed'
            );
            UPDATE settings SET value='30000' WHERE key='safety_reserve_cents';
            INSERT INTO accounts(id,name,current_balance_cents,balance_as_of,include_in_safe_to_spend)
                VALUES (1,'Private demo account',340000,'2027-01-01',1);
        """)

    def report(self, **args):
        self.db.commit()
        options = dict(account_id=1, as_of=date(2027, 1, 1), daily_cents=1500,
                       reconciled=True, covered_until=date(2027, 1, 31))
        return compare_database(self.path, **{**options, **args})

    def plan(self, label, amount, day=2, kind="commitment"):
        return self.db.execute("""
            INSERT INTO planned_transactions(account_id,due_date,label,amount_cents,kind)
            VALUES(1,?,?,?,?)
        """, (date(2027, 1, day).isoformat(), label, amount, kind)).lastrowid

    def booked(self, label, amount, category="Alimentation"):
        self.db.execute("UPDATE accounts SET current_balance_cents=current_balance_cents+? WHERE id=1",
                        (amount,))
        return self.db.execute("""
            INSERT INTO transactions(account_id,booking_date,label,amount_cents,category)
            VALUES(1,'2027-01-01',?,?,?)
        """, (label, amount, category)).lastrowid

    def recurring(self, label="Subscription", amount=-1000, day=4, frequency="monthly",
                  anchor=None, kind="commitment"):
        self.db.execute("""
            INSERT INTO recurring_transactions(account_id,label,amount_cents,day_of_month,
                                               frequency,next_occurrence,kind)
            VALUES(1,?,?,?,?,?,?)
        """, (label, amount, day, frequency, anchor, kind))

    def offline_backup(self):
        self.db.commit()
        backup = self.path.parent / "flow-20270101-120000-000001.db"
        backup.write_bytes(self.path.read_bytes())
        return backup

    def private_data(self, backup, answers, *, day=date(2027, 1, 1), balance=340001):
        with patch.object(local, "today", return_value=day), \
                patch.object(local, "_read_observation", return_value=(day, balance)), \
                patch.object(local, "_budget", return_value=1500), \
                patch.object(replay.sys.stdin, "isatty", return_value=True), \
                patch("builtins.input", side_effect=answers), redirect_stderr(io.StringIO()), \
                replay.closed_backup(backup) as db:
            return local._prepare(db, day)

    def test_local_balance_is_not_masked_or_saved(self):
        self.plan("Sensitive private", -12345, 3)
        self.plan("Private credit", 201299, 12, "salary")
        backup = self.stale_copy()
        files, original = set(backup.parent.iterdir()), backup.read_bytes()
        data = self.private_data(backup, ["2027-01-31", "RAPPROCHE", "VALIDE"])
        self.assertTrue(data["snapshot"]["private"])
        self.assertEqual(data["initial"]["balance"], 340001)
        self.assertEqual(data["initial"]["extra"], 340001 - 12345 - 30000 - 46500)
        self.assertEqual(data["initial"]["closing"], 340001 - 12345 - 46500 + 201299)
        page = local.render_html(data)
        self.assertNotIn("Sensitive private", page)
        self.assertNotIn("Private credit", page)
        self.assertNotIn(str(backup), page)
        self.assertEqual(original, backup.read_bytes())
        self.assertEqual(files, set(backup.parent.iterdir()))

    def test_local_reconciliation_and_coverage_cannot_be_assumed(self):
        backup = self.offline_backup()
        for answers, reason in ((["2027-01-20"], "incomplete_calendar"),
                                (["2027-01-31", ""], "unreconciled"),
                                (["2027-01-31", "RAPPROCHE", ""], "schedule_not_confirmed")):
            with self.assertRaisesRegex(reader.ReviewRequired, reason):
                self.private_data(backup, answers)

    def test_local_manual_and_month_end_are_separate(self):
        backup = self.manual_copy()
        before = backup.read_bytes()
        data = self.private_data(backup, ["2027-01-01", "2027-01-25", "RAPPROCHE", "VALIDE"],
                                 day=date(2026, 12, 27))
        v = data["initial"]
        self.assertTrue(data["snapshot"]["reviewed"])
        self.assertEqual((v["monthDays"], v["monthDue"], v["due"]), (5, 0, 12345))
        self.assertEqual(v["closing"], 340001 - 7500)
        self.assertEqual(v["extra"], 340001 - 45000 - 12345 - 30000)
        self.assertEqual(data["snapshot"]["dates"][5], "01/01")
        self.assertEqual(backup.read_bytes(), before)
        with self.assertRaisesRegex(reader.ReviewRequired, "manual_review_cancelled"):
            self.private_data(backup, [""], day=date(2026, 12, 27))

    def test_local_stops_on_duplicate_and_bad_calendar(self):
        self.plan("Consult", -10007)
        self.plan("Consult", -10007)
        with self.assertRaisesRegex(reader.ReviewRequired, "possible_duplicate_plan"):
            self.private_data(self.offline_backup(), ["2027-01-31", "RAPPROCHE"])

    def test_local_day_check_blocks_a_one_cent_error(self):
        backup = self.offline_backup()
        original_display = local._display
        def tamper(s, report):
            data = original_display(s, report)
            data["initial"]["curve"][2] += 1
            return data
        with patch.object(local, "_display", side_effect=tamper):
            with self.assertRaisesRegex(reader.ReviewRequired, "daily_check_failed"):
                self.private_data(backup, ["2027-01-31", "RAPPROCHE"])

    def test_local_rejects_pipe_and_never_opens_backup(self):
        output = io.StringIO()
        with patch.object(local.sys.stdin, "isatty", return_value=False), \
                patch.object(local, "closed_backup") as opened, redirect_stdout(output):
            self.assertEqual(local.main(["--backup", "flow.db"]), 1)
        opened.assert_not_called()
        self.assertEqual(json.loads(output.getvalue())["status"], "terminal_required")

    def test_local_cli_shares_only_a_status(self):
        class Tty(io.StringIO):
            def isatty(self):
                return True
        backup = self.stale_copy()
        with patch.object(local, "today", return_value=date(2027, 1, 1)), \
                patch.object(local.sys.stdin, "isatty", return_value=True), \
                patch.object(local, "_read_observation", return_value=(date(2027, 1, 1), 356201)), \
                patch("builtins.input", side_effect=["2027-01-31", "RAPPROCHE", "VALIDE", ""]), \
                patch.object(local.getpass, "getpass", return_value="14,33"), \
                redirect_stderr(Tty()) as private, redirect_stdout(Tty()) as public:
            self.assertEqual(local.main(["--backup", str(backup)]), 0)
        self.assertIn("3562,01", private.getvalue())
        self.assertEqual(json.loads(public.getvalue()), {"mode": "local_read_only",
                         "status": "reviewed", "daily_balances": "checked", "schedule": "user_attested"})

    def test_preview_copy_round_trip_across_month_end(self):
        self.db.execute("UPDATE accounts SET balance_as_of='2027-01-26'")
        self.plan("Private unique label", -84765, 27)
        self.plan("Private investment", -5034, 28, "investment")
        self.plan("Private income", 204100, 30, "salary")
        self.recurring("Private transfer", -68075, 4, anchor="2027-02-04", kind="transfer")
        backup = self.offline_backup()
        before = backup.read_bytes()
        files = set(backup.parent.iterdir())
        with patch.object(replay, "_populate", wraps=replay._populate) as populate:
            report, page = preview_ui.preview(backup, date(2027, 1, 26))
            populate.assert_called_once()
        self.assertEqual(report["status"], "compared")
        self.assertEqual(backup.read_bytes(), before)
        self.assertEqual(set(backup.parent.iterdir()), files)
        self.assertIn("default-src 'none'", page)
        for marker in ("Private", "84765", "204100", "68075", "2027-01-26", "2055-02-04",
                       str(backup), "planned:", "recurring:"):
            self.assertNotIn(marker, page)
        payload = json.loads(page.split('type="application/json">')[1].split('</script>')[0])
        view = payload["initial"]
        self.assertIsNone(payload["cases"])
        self.assertEqual((view["monthDays"], len(view["curve"])), (6, 30))
        self.assertEqual((view["monthDue"], view["due"]), (1274+1411, 1274+1411+1685))
        self.assertEqual(view["monthLiving"], 6 * 1500)
        self.assertEqual(view["closing"], 1137 - 1274 - 1411 + 1548 - 6 * 1500)
        self.assertEqual(view["closing"], view["curve"][5])
        self.assertEqual(view["low"], view["closing"] - 1685 - 24 * 1500)
        self.assertEqual(view["lowDay"], 30)
        self.assertEqual(payload["events"][-1][3], 10)

    def test_preview_source_is_read_only_even_during_projection(self):
        backup = self.offline_backup()
        populate = replay._populate

        def checked(source, target, **kwargs):
            self.assertEqual(source.execute("PRAGMA query_only").fetchone()[0], 1)
            self.assertEqual(source.execute("PRAGMA trusted_schema").fetchone()[0], 0)
            with self.assertRaises(sqlite3.OperationalError):
                source.execute("UPDATE accounts SET id=id WHERE 0")
            return populate(source, target, **kwargs)

        with patch.object(replay, "_populate", side_effect=checked):
            self.assertEqual(preview_ui.preview(backup, date(2027, 1, 1))[0]["status"], "compared")

    def test_preview_never_renders_a_fallback_on_block(self):
        backup = self.stale_copy()
        for path, code in ((backup, "stale_balance"), (backup.parent / "flow.db", "backup_required")):
            report, page = preview_ui.preview(path, date(2027, 1, 1))
            self.assertEqual(report["status"], code)
            self.assertIsNone(page)
        Path(str(backup) + "-wal").touch()
        report, page = preview_ui.preview(backup, date(2027, 1, 1))
        self.assertEqual(report["status"], "closed_backup_required")
        self.assertIsNone(page)

    def test_preview_rejects_duplicate_and_unverified_sources(self):
        self.plan("Private duplicate", -9876)
        self.plan("Private duplicate", -9876)
        report, page = preview_ui.preview(self.offline_backup(), date(2027, 1, 1))
        self.assertEqual(report["status"], "possible_duplicate_plan")
        self.assertIsNone(page)

    def test_preview_manual_review_visible_only_on_verified_simulation(self):
        backup = self.manual_copy()
        day = date(2026, 12, 26)
        original = backup.read_bytes()
        with patch.object(replay.sys.stdin, "isatty", return_value=True), \
                patch("builtins.input", return_value="2027-01-01"), redirect_stderr(io.StringIO()), \
                patch.object(replay, "_read_observation", return_value=(day, 345678)):
            report, page = preview_ui.preview(backup, day, observe_balance=True, review_manual=True)
        self.assertEqual(report["backup_status"], "stale_balance")
        self.assertIn('"stale":true,"reviewed":true,"observed":true', page)
        self.assertNotRegex(page, "345678|Synthetic debit|2026-12-26")
        self.assertEqual(backup.read_bytes(), original)
        report, page = preview_ui.preview(backup, day, observe_balance=True)
        self.assertEqual(report["status"], "unverified_recurrence")
        self.assertIsNone(page)

    def test_preview_cli_dry_run_private_create_and_no_overwrite(self):
        backup = self.offline_backup()
        path = backup.parent / "flow.html"
        args = ["--as-of", "2027-01-01", "--backup", str(backup), "--output", str(path)]
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(preview_ui.main(args), 0)
        self.assertEqual(json.loads(output.getvalue())["preview"], "dry_run")
        self.assertFalse(path.exists())
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(preview_ui.main(args + ["--apply"]), 0)
        self.assertEqual(json.loads(output.getvalue())["preview"], "created")
        self.assertNotIn(str(path), output.getvalue())
        if sys.platform != 'win32':
            self.assertEqual(path.stat().st_mode & 0o077, 0)
        before = path.read_bytes()
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(preview_ui.main(args + ["--apply"]), 1)
        self.assertEqual(json.loads(output.getvalue())["preview"], "output_exists")
        self.assertEqual(before, path.read_bytes())

    def test_replay_cli_uses_only_synthetic_data_and_leaves_no_files(self):
        self.plan("Private salary", 245678, 15, "salary")
        self.recurring("Private subscription")
        self.booked("Private shop", -9887, "Sensitive")
        self.db.execute("INSERT INTO settings(key,value) VALUES ('custom','Private secret')")
        backup = self.offline_backup()
        before = backup.read_bytes()
        files = set(backup.parent.iterdir())
        def verify(db, today):
            self.assertEqual(today, date(2055, 1, 1))
            self.assertEqual(db.execute("PRAGMA database_list").fetchone()[2], "")
            self.assertEqual(db.execute("PRAGMA query_only").fetchone()[0], 1)
            dump = " ".join(db.iterdump())
            for value in ("Private", "Sensitive", "2027-01-01", "245678", "-9887", "340000"):
                self.assertNotIn(value, dump)
            return simulate(db, today)
        simulate = replay._simulate
        with patch.object(replay, "_simulate", side_effect=verify) as handler:
            with redirect_stdout(io.StringIO()) as output:
                self.assertEqual(replay.main(["--backup", str(backup), "--as-of", "2027-01-01"]), 0)
            handler.assert_called_once()
        result = json.loads(output.getvalue())
        self.assertEqual(result["status"], "compared")
        self.assertEqual(result["bridge"], "balanced")
        self.assertEqual(result["mode"], "synthetic_only")
        self.assertEqual(result["components"], ["living"])
        self.assertNotRegex(output.getvalue(), r"[0-9]|Private|Sensitive")
        self.assertEqual(before, backup.read_bytes())
        self.assertEqual(files, set(backup.parent.iterdir()))

    def test_replay_rejects_live_paths_and_sidecars_before_opening(self):
        backup = self.offline_backup()
        Path(str(backup) + "-wal").touch()
        with patch.object(replay.sqlite3, "connect") as connect:
            for path in (backup, backup.parent / "flow.db", self.path):
                result = replay.replay(path, date(2027, 1, 1))
                self.assertIn(result["status"], {"backup_required", "closed_backup_required"})
            connect.assert_not_called()

    def test_replay_preserves_duplicates_without_exposing_ids(self):
        self.plan("PRIVATE   Label", -11000)
        self.plan("private label", -11000)
        self.assertEqual(replay.replay(self.offline_backup(), date(2027, 1, 1)),
                         {"mode": "synthetic_only", "status": "possible_duplicate_plan"})

    def test_replay_keeps_balance_age_and_does_not_backdate(self):
        backup = self.offline_backup()
        for day, expected in [(date(2027, 1, 9), "stale_balance"),
                              (date(2026, 12, 31), "future_balance")]:
            self.assertEqual(replay.replay(backup, day),
                             {"mode": "synthetic_only", "status": expected})

    def stale_copy(self):
        self.db.execute("UPDATE accounts SET balance_as_of='2023-12-01'")
        return self.offline_backup()

    def manual_copy(self):
        self.recurring("Synthetic debit", -12345, 1, kind="transfer")
        self.db.execute("UPDATE recurring_transactions SET detection_status='manual' "
                        "WHERE label='Synthetic debit'")
        return self.stale_copy()

    def review_schedule(self, backup, answer):
        day = date(2026, 12, 26)
        with patch.object(replay.sys.stdin, "isatty", return_value=True), \
                patch("builtins.input", return_value=answer), redirect_stderr(io.StringIO()), \
                patch.object(replay, "_read_observation", return_value=(day, 345678)) as prompt:
            result = replay.replay(backup, day, observe_balance=True, review_manual=True)
            if result.get("mode") != "synthetic_with_local_observation":
                prompt.assert_not_called()
        return result

    def test_operational_manual_review_is_session_only(self):
        self.recurring("Synthetic debit", -12345, 1, kind="transfer")
        self.db.execute("UPDATE recurring_transactions SET detection_status='manual'")
        row_id = self.db.execute("SELECT id FROM recurring_transactions").fetchone()[0]
        self.assertEqual(self.report()["status"], "unverified_recurrence")
        result = self.report(manual=(row_id, date(2027, 1, 1)))
        self.assertEqual(result["status"], "available", result)
        self.assertEqual(result["v7"]["outflows_by_kind_cents"]["transfer"], 12345)
        self.assertEqual(self.report(manual=(row_id, date(2027, 3, 1)))["status"], "invalid_manual_date")
        self.assertEqual(self.report(manual=(row_id+100, None))["status"], "manual_review_unavailable")
        self.assertEqual(self.db.execute("SELECT detection_status FROM recurring_transactions").fetchone()[0], "manual")
        self.assertEqual(self.report()["status"], "unverified_recurrence")

    def test_future_posting_blocks_operational_projection(self):
        self.db.execute("INSERT INTO transactions(account_id,booking_date,amount_cents,label) VALUES(1,'2027-01-02',-1000,'Test future')")
        self.assertEqual(self.report()["status"], "future_posting")

    def test_manual_schedule_remains_unverified_by_default(self):
        backup = self.manual_copy()
        with patch.object(replay, "_read_observation") as prompt:
            report = replay.replay(backup, date(2026, 12, 26), observe_balance=True)
        prompt.assert_not_called()
        self.assertEqual(report["status"], "unverified_recurrence")
        self.assertEqual(report["reasons"]["manual_review"], 1)
        self.assertEqual(report["reasons"]["detection_pending"], 0)

    def test_manual_schedule_december_paid_january_due_and_no_persistence(self):
        backup = self.manual_copy()
        before = backup.read_bytes()
        with patch.object(replay, "_compare", wraps=replay._compare) as compare:
            result = self.review_schedule(backup, "2027-01-01")
        self.assertEqual(result["status"], "compared")
        self.assertEqual(result["manual_schedule"], "reviewed_for_simulation")
        self.assertEqual(result["backup_status"], "stale_balance")
        snapshot = compare.call_args.args[1]
        self.assertEqual([(e.on, e.kind) for e in snapshot.occurrences],
                         [(date(2055, 1, 1), "transfer")])
        self.assertNotRegex(json.dumps(result), "Synthetic debit|12345|345678|2027|2055")
        self.assertEqual(before, backup.read_bytes())
        self.assertEqual(replay.replay(backup, date(2026, 12, 26),
                                       check_recurrences=True)["blocked"], 1)

    def test_manual_schedule_preserves_overdue_payment_and_next_month(self):
        with patch.object(replay, "_compare", wraps=replay._compare) as compare:
            result = self.review_schedule(self.manual_copy(), "2026-12-01")
        self.assertEqual(result["status"], "compared")
        self.assertEqual([e.on for e in compare.call_args.args[1].occurrences],
                         [date(2054, 12, 1), date(2055, 1, 1)])

    def test_manual_schedule_explicit_end_only_affects_one_series(self):
        self.recurring("Independent", -7600, 29)
        with patch.object(replay, "_compare", wraps=replay._compare) as compare:
            result = self.review_schedule(self.manual_copy(), "FIN")
        self.assertEqual(result["status"], "compared")
        self.assertEqual([e.kind for e in compare.call_args.args[1].occurrences], ["commitment"])

    def test_manual_schedule_cancel_and_wrong_dates_block_before_balance(self):
        backup = self.manual_copy()
        self.assertEqual(self.review_schedule(backup, "")["status"], "manual_review_cancelled")
        for value in ("2026-11-30", "2027-02-01", "2026-12-32", "yes"):
            self.assertEqual(self.review_schedule(backup, value)["status"], "invalid_manual_date")

    def test_manual_schedule_never_overrides_another_pending_row(self):
        self.recurring("Second", -2500, 2)
        self.db.execute("UPDATE recurring_transactions SET detection_status='proposed'")
        result = self.review_schedule(self.manual_copy(), "FIN")
        self.assertEqual(result["status"], "unverified_recurrence")
        self.assertEqual(result["blocked"], 2)

    def test_manual_schedule_refuses_conflicting_sources_and_invalid_validation(self):
        self.manual_copy()
        for source, status in [("history", "confirmed"), ("manual", "pending")]:
            self.db.execute("UPDATE recurring_transactions SET source_type=?,validation_status=?",
                            (source, status))
            result = self.review_schedule(self.offline_backup(), "FIN")
            self.assertEqual(result["status"], "manual_review_unavailable")

    def test_manual_schedule_does_not_override_payment_check(self):
        self.db.execute("INSERT INTO transactions(account_id,booking_date,label,amount_cents) "
                        "VALUES(1,'2026-12-01','Synthetic debit',-12345)")
        result = self.review_schedule(self.manual_copy(), "2026-12-01")
        self.assertEqual(result["status"], "possible_payment")

    def test_recurrence_diagnosis_counts_each_blocked_row_once(self):
        self.recurring("Pending")
        self.recurring("Confirmed detection")
        self.db.execute("UPDATE recurring_transactions SET validation_status='pending'")
        self.db.execute("UPDATE recurring_transactions SET detection_status='proposed' WHERE id=1")
        self.recurring("Missing")
        self.db.execute("UPDATE recurring_transactions SET source_type='history' WHERE id=3")
        backup = self.stale_copy()
        original = backup.read_bytes()
        report = replay.replay(backup, date(2026, 12, 26), check_recurrences=True)
        self.assertEqual(report["status"], "unverified_recurrence")
        self.assertEqual(report["blocked"], 3)
        self.assertEqual(report["reasons"]["validation_required"], 2)
        self.assertEqual(report["reasons"]["detection_pending"], 1)
        self.assertEqual(report["reasons"]["missing_last_seen"], 1)
        self.assertEqual(backup.read_bytes(), original)

    def test_recurrence_diagnosis_age_boundary_and_long_cycles(self):
        for day, frequency in [("2026-11-11", "monthly"), ("2026-11-10", "monthly"),
                               ("2026-11-10", "quarterly"), ("2026-11-10", "yearly"),
                               ("invalid", "monthly")]:
            self.recurring(frequency, frequency=frequency)
            self.db.execute("UPDATE recurring_transactions SET source_type='auto',last_seen_date=? "
                            "WHERE id=last_insert_rowid()", (day,))
        r = replay.replay(self.stale_copy(), date(2026, 12, 26), check_recurrences=True)
        self.assertEqual(r["threshold_days"], 45)
        self.assertEqual(r["blocked"], 4)
        self.assertEqual(r["reasons"]["stale_last_seen"], 3)
        self.assertEqual(r["reasons"]["invalid_last_seen"], 1)
        self.assertEqual(r["stale_quarterly_or_yearly"], 2)

    def test_recurrence_diagnosis_scope_and_exclusions(self):
        self.db.execute("INSERT INTO accounts(name,include_in_safe_to_spend) VALUES('B',0)")
        self.recurring("Rejected")
        self.recurring("Inactive")
        self.recurring("Other account")
        self.recurring("Credit", amount=1000, kind="salary")
        self.db.execute("UPDATE recurring_transactions SET validation_status='pending'")
        self.db.execute("UPDATE recurring_transactions SET detection_status='rejected' WHERE id=1")
        self.db.execute("UPDATE recurring_transactions SET is_active=0 WHERE id=2")
        self.db.execute("UPDATE recurring_transactions SET account_id=2 WHERE id=3")
        self.recurring("Manual")
        with patch.object(replay, "_simulate") as simulate:
            r = replay.replay(self.stale_copy(), date(2026, 12, 26), check_recurrences=True)
        simulate.assert_not_called()
        self.assertEqual((r["status"], r["blocked"]), ("recurrences_clear", 0))
        self.assertEqual(r["backup_status"], "stale_balance")

    def test_recurrence_diagnosis_cli_redacted_before_balance_prompt(self):
        self.recurring("Private service", amount=-987654)
        self.db.execute("UPDATE recurring_transactions SET source_type='detected',"
                        " last_seen_date='2025-01-03'")
        backup = self.stale_copy()
        args = ["--as-of", "2026-12-26", "--backup", str(backup)]
        for mode in ("--check-recurrences", "--observe-balance"):
            with patch.object(replay, "_read_observation") as prompt, \
                    patch.object(replay, "_populate") as populate, redirect_stdout(io.StringIO()) as out:
                self.assertEqual(replay.main(args + [mode]), 1)
            prompt.assert_not_called()
            populate.assert_not_called()
            self.assertNotRegex(out.getvalue(), "Private|987654|2025|2026|review_ids")
            r = json.loads(out.getvalue())
            self.assertEqual(r["mode"], "recurrence_check")
            self.assertEqual(r["blocked"], 1)
            self.assertEqual(r["reasons"]["stale_last_seen"], 1)

    def test_local_observation_replaces_both_fields_only_in_synthetic_run(self):
        backup = self.stale_copy()
        original = backup.read_bytes()
        files = set(backup.parent.iterdir())
        simulate = replay._simulate
        def verify(db, today):
            balance, observed = db.execute(
                "SELECT current_balance_cents,balance_as_of FROM accounts").fetchone()
            self.assertLess(balance, 0)
            self.assertNotEqual(balance, -87543)
            self.assertEqual(observed, "2052-01-01")
            return simulate(db, today)
        with patch.object(replay.sys.stdin, "isatty", return_value=True), \
                patch("builtins.input", return_value="2024-01-01"), \
                patch.object(replay.getpass, "getpass", return_value="-875,43"), \
                patch.object(replay, "_simulate", side_effect=verify), \
                redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
            code = replay.main(["--as-of", "2024-01-01", "--backup", str(backup), "--observe-balance"])
        self.assertEqual(code, 0)
        result = json.loads(out.getvalue())
        self.assertEqual(result["mode"], "synthetic_with_local_observation")
        self.assertEqual(result["backup_status"], "stale_balance")
        self.assertEqual(result["status"], "compared")
        self.assertNotIn("875", out.getvalue() + err.getvalue())
        self.assertEqual(backup.read_bytes(), original)
        self.assertEqual(set(backup.parent.iterdir()), files)
        self.assertEqual(replay.replay(backup, date(2024, 1, 1))["status"], "stale_balance")

    def test_local_observation_never_reads_from_pipe(self):
        with patch.object(replay.sys.stdin, "isatty", return_value=False), \
                patch.object(replay.getpass, "getpass") as prompt:
            result = replay.replay(self.stale_copy(), date(2024, 1, 1), observe_balance=True)
        prompt.assert_not_called()
        self.assertEqual(result["status"], "terminal_required")

    def test_local_observation_requires_same_day_before_amount(self):
        with patch.object(replay.sys.stdin, "isatty", return_value=True), \
                patch("builtins.input", return_value="2023-12-31"), \
                patch.object(replay.getpass, "getpass") as prompt, redirect_stderr(io.StringIO()):
            result = replay.replay(self.stale_copy(), date(2024, 1, 1), observe_balance=True)
        prompt.assert_not_called()
        self.assertEqual(result["status"], "observation_date_mismatch")

    def test_local_observation_exact_cents_and_rejection_of_ambiguous_values(self):
        day = date(2024, 1, 1)
        with patch.object(replay.sys.stdin, "isatty", return_value=True), \
                patch("builtins.input", return_value=day.isoformat()), \
                patch.object(replay.getpass, "getpass") as prompt, redirect_stderr(io.StringIO()):
            for value, expected in [("0", 0), ("-0.01", -1), ("42,7", 4270), ("12.34", 1234)]:
                prompt.return_value = value
                self.assertEqual(replay._read_observation(day), (day, expected))
            for value in ("", "12,345", "1.200,00", "1e2", "NaN", "1 000"):
                prompt.return_value = value
                with self.assertRaisesRegex(replay.ReviewRequired, "invalid_observation"):
                    replay._read_observation(day)
            prompt.side_effect = replay.getpass.GetPassWarning()
            with self.assertRaisesRegex(replay.ReviewRequired, "observation_cancelled"):
                replay._read_observation(day)

    def test_local_observation_preserves_duplicate_guard(self):
        self.plan("Repeated", -4000)
        self.plan("Repeated", -4000)
        with patch.object(replay, "_read_observation", return_value=(date(2027, 1, 1), 0)):
            result = replay.replay(self.stale_copy(), date(2027, 1, 1), observe_balance=True)
        self.assertEqual(result["backup_status"], "stale_balance")
        self.assertEqual(result["status"], "possible_duplicate_plan")

    def test_local_observation_refuses_current_or_ambiguous_account_before_prompt(self):
        with patch.object(replay, "_read_observation") as prompt:
            current = replay.replay(self.offline_backup(), date(2027, 1, 1), observe_balance=True)
            self.assertEqual(current["status"], "stale_backup_required")
            self.db.execute("INSERT INTO accounts(name,include_in_safe_to_spend) VALUES('B',1)")
            multiple = replay.replay(self.stale_copy(), date(2027, 1, 1), observe_balance=True)
            self.assertEqual(multiple["status"], "account_scope")
            prompt.assert_not_called()

    def test_replay_remaps_payment_links(self):
        payment = self.booked("Private joint", -11000)
        plan = self.plan("Private joint", -11000, 2, "transfer")
        self.db.execute("UPDATE planned_transactions SET status='matched' WHERE id=?", (plan,))
        self.db.execute("INSERT INTO planned_transaction_matches(planned_transaction_id,"
                        "transaction_id) VALUES(?,?)", (plan, payment))
        self.assertEqual(replay.replay(self.offline_backup(), date(2027, 1, 1))["status"], "compared")

    def test_replay_fails_closed_for_wrong_schema_or_invalid_file(self):
        self.db.execute("DROP TABLE recurring_transactions")
        backup = self.offline_backup()
        self.assertEqual(replay.replay(backup, date(2027, 1, 1))["status"], "unsupported_schema")
        backup.write_bytes(b"private malformed file")
        self.assertEqual(replay.replay(backup, date(2027, 1, 1))["status"], "backup_read_error")

    def test_reference_and_file_unchanged(self):
        for args in [
            ("Joint", -120000, 2, "transfer"), ("Second", -15000, 2, "transfer"),
            ("Safety", -30000, 3, "saving"), ("House", -30000, 3, "saving"),
            ("Flat", -24000, 10), ("Tax", -11000, 15), ("Mobile", -4000, 22),
            ("Private employer", 320000, 28, "salary"),
        ]:
            self.plan(*args)
        self.db.commit()
        original = self.path.read_bytes()
        result = self.report()
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(self.report(), result)
        self.assertNotIn("Private", json.dumps(result))
        self.assertEqual(result["v6"]["total_cents"], 271000)
        self.assertEqual(result["v7"]["remaining_cents"], 76000)
        self.assertEqual(result["v7"]["extra_purchase_cents"], 29500)
        self.assertEqual(result["v7"]["month_end_cents"], 379500)
        self.assertEqual(result["v7_minus_v6_cents"]["month_end"], -46500)
        self.assertEqual(result["month_end_bridge_cents"],
                         {"credits": 0, "debits": 0, "living": -46500})
        self.assertEqual(result["v7_minus_v6_cents"]["remaining_before_living_vs_clamped_total"], -195000)

    def assert_duplicate_blocked(self, kind, amount):
        ids = [self.plan("Private Demo", amount, 28, kind) for _ in range(2)]
        self.db.commit()
        original = self.path.read_bytes()
        self.assertEqual(self.report(), {
            "status": "possible_duplicate_plan",
            "review_ids": [f"planned:{i}" for i in ids],
        })
        self.assertEqual(self.path.read_bytes(), original)

    def test_duplicate_salary(self):
        self.assert_duplicate_blocked("salary", 200000)

    def test_duplicate_commitment(self):
        self.assert_duplicate_blocked("commitment", -11000)

    def test_duplicate_transfer(self):
        self.assert_duplicate_blocked("transfer", -40000)

    def test_duplicate_saving(self):
        self.assert_duplicate_blocked("saving", -10000)

    def test_duplicate_refund(self):
        self.assert_duplicate_blocked("refund", 6000)

    def test_label_normalization_and_category_change_cannot_hide_duplicate(self):
        self.plan("  PRIVATE  demo ", -2000)
        self.plan("Private demo", -2000, kind="transfer")
        self.assertEqual(self.report()["status"], "possible_duplicate_plan")

    def test_different_day_label_amount_or_direction_remains_distinct(self):
        self.plan("A", -1000)
        self.plan("A", -1000, 3)
        self.plan("B", -1000)
        self.plan("A", -1100)
        self.plan("A", 1000, kind="refund")
        self.assertEqual(self.report()["v7"]["month_end_cents"], 340000 - 46500 - 4100 + 1000)

    def test_only_active_in_scope_plans_can_block(self):
        self.plan("Fee", -2000)
        other = self.plan("Fee", -2000)
        self.db.execute("UPDATE planned_transactions SET status='cancelled' WHERE id=?", (other,))
        self.db.execute("INSERT INTO planned_transactions(account_id,due_date,label,amount_cents)"
                        " VALUES(1,'2027-03-01','Later',-1000),(1,'2027-03-01','Later',-1000)")
        self.assertEqual(self.report()["status"], "available")

    def test_distinct_attestation_counts_both_only_for_one_run(self):
        a, b = [self.plan("Fee", -2000) for _ in range(2)]
        r = self.report(distinct_plans=((b, a),))
        self.assertEqual(r["v7"]["month_end_cents"], 340000 - 46500 - 4000)
        self.assertEqual(r["assumptions"]["distinct_plans"], [[a, b]])
        self.assertEqual(self.report()["status"], "possible_duplicate_plan")

    def test_partial_stale_or_repeated_ids_never_authorize_a_group(self):
        a, b, c = [self.plan("Fee", -2000) for _ in range(3)]
        for group in ((a, b), (a, a, b, c), (a, b, c, 99), (a,), (True, b, c)):
            with self.subTest(group=group):
                self.assertEqual(self.report(distinct_plans=(group,))["status"],
                                 "invalid_distinct_plans")
        self.assertEqual(self.report(distinct_plans=((a, b, c),))["status"], "available")

    def test_distinct_attestation_does_not_override_other_checks(self):
        a, b = [self.plan("Fee", -2000) for _ in range(2)]
        c, d = [self.plan("Other", -3000) for _ in range(2)]
        self.assertEqual(self.report(distinct_plans=((a, b),))["review_ids"],
                         [f"planned:{c}", f"planned:{d}"])
        self.assertEqual(self.report(distinct_plans=((a, b), (c, d)))["status"], "available")
        self.recurring("Fee", -2000, 2)
        self.assertEqual(self.report(distinct_plans=((a, b), (c, d)))["status"],
                         "overlapping_sources")

    def test_duplicate_cli_redaction_and_explicit_confirmation(self):
        a, b = [self.plan("Sensitive", -2000) for _ in range(2)]
        self.db.commit()
        args = ["--db", str(self.path), "--account-id", "1", "--as-of", "2027-01-01",
                "--daily-cents", "1500", "--covered-until", "2027-01-31", "--reconciled"]
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(main(args), 1)
        self.assertEqual(json.loads(output.getvalue()), {"status": "possible_duplicate_plan"})
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(main(args + ["--distinct-plans", str(a), str(b)]), 0)
        self.assertEqual(json.loads(output.getvalue()),
                         {"status": "available", "comparison": "same_account_and_horizon"})

    def test_connection_enforces_both_read_only_guards(self):
        connect = sqlite3.connect
        calls = []

        def observe(filename, **kwargs):
            calls.append(filename)
            self.assertTrue(kwargs["uri"])
            return connect(filename, **kwargs)

        def try_write(conn, snapshot):
            self.assertEqual(conn.execute("PRAGMA query_only").fetchone()[0], 1)
            self.assertTrue(conn.in_transaction)
            with self.assertRaises(sqlite3.OperationalError):
                conn.execute("UPDATE accounts SET current_balance_cents=0")
            return {}

        with patch("app.cashflow_v7_sqlite.sqlite3.connect", observe), \
                patch("app.cashflow_v7_sqlite._compare", try_write):
            self.report()
        self.assertEqual(calls, [self.path.resolve().as_uri() + "?mode=ro"])

    def test_missing_file_not_created(self):
        missing = self.path.with_name("absent.sqlite")
        with self.assertRaises(FileNotFoundError):
            compare_database(missing, account_id=1, as_of=date(2027, 1, 1), daily_cents=1)
        self.assertFalse(missing.exists())

    def test_no_evidence_no_amounts(self):
        self.assertEqual(self.report(reconciled=False)["status"], "unreconciled")
        self.assertEqual(self.report(covered_until=None)["status"], "incomplete_calendar")
        self.db.execute("UPDATE accounts SET balance_as_of='2026-12-24'")
        self.assertNotIn("v7", self.report())
        self.assertEqual(self.report()["status"], "stale_balance")
        self.db.execute("UPDATE accounts SET balance_as_of='invalid'")
        self.assertEqual(self.report()["status"], "invalid_source_data")

    def test_payment_link_replaces_reservation_once(self):
        planned = self.plan("Joint", -120000, 2, "transfer")
        before = self.report()["v7"]
        paid = self.booked("Joint", -120000, "Transfert interne")
        self.assertEqual(self.report()["status"], "possible_payment")
        self.db.execute("INSERT INTO planned_transaction_matches(planned_transaction_id,transaction_id)"
                        " VALUES(?,?)", (planned, paid))
        self.db.execute("UPDATE planned_transactions SET status='matched'")
        after = self.report()["v7"]
        self.assertEqual(after["balance_cents"], 220000)
        self.assertEqual(after["remaining_cents"], before["remaining_cents"])
        self.assertEqual(after["extra_purchase_cents"], before["extra_purchase_cents"])
        self.assertEqual(after["month_end_cents"], before["month_end_cents"])

    def test_invalid_match_blocks(self):
        self.plan("Test", -900)
        self.db.execute("UPDATE planned_transactions SET status='matched'")
        self.assertEqual(self.report()["status"], "invalid_payment_link")

    def test_daily_allowance_and_separate_purchases(self):
        before = self.report()["v7"]
        self.booked("Bakery", -1000)
        after = self.report()["v7"]
        self.assertEqual(before["extra_purchase_cents"], after["extra_purchase_cents"])
        self.booked("Bakery", -1000)
        self.assertEqual(self.report()["v7"]["extra_purchase_cents"],
                         before["extra_purchase_cents"] - 500)

    def test_pending_savings_goal_never_reserved_by_itself(self):
        self.db.execute("INSERT INTO financial_goals(name,target_cents,monthly_contribution_cents)"
                        " VALUES('Example',300000,30000)")
        self.assertEqual(self.report()["v7"]["remaining_cents"], 310000)
        self.plan("Goal", -30000, kind="saving")
        self.assertEqual(self.report()["v7"]["remaining_cents"], 280000)

    def test_recurring_transfer_counted_once_per_week(self):
        self.recurring("Transfer", -5000, 1, "weekly", "2027-01-01", "transfer")
        report = self.report()
        self.assertEqual(report["v7"]["outflows_by_kind_cents"], {"transfer": 25000})
        self.assertEqual(len(set(x["source"] for x in report["sources"])), 5)
        self.assertEqual(report["v7_minus_v6_cents"]["remaining_before_living_vs_clamped_total"], -25000)

    def test_ambiguous_source_blocks(self):
        self.recurring()
        self.plan("Subscription", -1000, 4)
        self.assertEqual(self.report()["status"], "overlapping_sources")

    def test_unverified_historical_recurrence_blocks(self):
        self.recurring()
        self.db.execute("UPDATE recurring_transactions SET source_type='history',last_seen_date='2026-01-01'")
        self.assertEqual(self.report()["status"], "unverified_recurrence")

    def test_cycle_reserves_do_not_double_safety(self):
        self.db.executescript("""
            INSERT INTO cycle_reserves(cycle_month,label,amount_cents,kind) VALUES
              ('2027-01','Safety',20000,'safety_reserve'),
              ('2027-01','Furniture',11000,'planned_commitment');
        """)
        r = self.report()
        self.assertEqual(r["v7"]["reserve_cents"], 20000)
        self.assertEqual(r["v7"]["remaining_cents"], 309000)
        self.assertEqual(r["sources"][0]["on"], "2027-01-01")

    def test_other_accounts_cannot_create_misleading_comparison(self):
        self.db.execute("INSERT INTO accounts(id,name,current_balance_cents) VALUES(2,'Other',999000)")
        self.db.execute("INSERT INTO planned_transactions(account_id,due_date,amount_cents,label)"
                        " VALUES(2,'2027-01-03',-4000,'Excluded')")
        r = self.report()
        self.assertEqual(r["comparison"], "different_account_scope")
        self.assertNotIn("v6", r)
        self.assertEqual(r["v7"]["remaining_cents"], 310000)
        self.db.execute("UPDATE accounts SET include_in_safe_to_spend=1")
        self.assertEqual(self.report()["status"], "account_scope")

    def test_month_end_distinct_from_late_income(self):
        self.db.execute("UPDATE accounts SET balance_as_of='2028-02-01'")
        self.recurring("Monthly", -6100, 31)
        self.db.execute("INSERT INTO planned_transactions(account_id,due_date,amount_cents,label,kind)"
                        " VALUES(1,'2028-03-05',90000,'Delayed','replacement')")
        r = self.report(as_of=date(2028, 2, 1), covered_until=date(2028, 3, 5))
        self.assertEqual(r["horizon_end"], "2028-03-05")
        self.assertEqual(r["sources"][0]["on"], "2028-02-29")
        self.assertEqual(r["v7"]["month_end_cents"], 340000 - 29 * 1500 - 6100)

    def test_december_close_excludes_january_transfer_but_remaining_reserves_it(self):
        self.db.execute("UPDATE accounts SET current_balance_cents=120000,balance_as_of='2026-12-26'")
        self.recurring("Transfer", -40000, 1, anchor="2027-01-01", kind="transfer")
        self.db.executescript("""
            INSERT INTO planned_transactions(account_id,due_date,label,amount_cents,kind) VALUES
            (1,'2026-12-10','Outstanding',-6000,'commitment'),
            (1,'2026-12-29','Income',100000,'salary');
        """)
        result = self.report(as_of=date(2026, 12, 26), covered_until=date(2027, 1, 24))
        self.assertEqual(result["v7"]["remaining_cents"], 44000)
        self.assertEqual(result["v7"]["month_end_cents"], 205000)
        self.assertEqual(result["v7"]["low_cents"], 108000)
        self.assertEqual(result["v7_minus_v6_cents"], {
            "remaining_before_living_vs_clamped_total": -46000, "low": -12000, "month_end": -15000})
        checks = result["delta_checks_cents"]
        self.assertEqual(checks["remaining"], {"recurring": -40000, "planned_and_cycle": -6000,
                                                "reserves": 0, "zero_floor": 0})
        self.assertEqual(checks["low"], {"scheduled_flows": -6000, "living": -4500, "intraday": -1500})
        self.assertEqual(checks["month_end_debits"], {"planned": -6000})
        self.assertEqual(result["month_end_bridge_cents"], {"credits": 0, "debits": -6000, "living": -9000})
        self.db.execute("DELETE FROM recurring_transactions")
        without = self.report(as_of=date(2026, 12, 26), covered_until=date(2027, 1, 24))
        self.assertEqual(without["v7"]["month_end_cents"], result["v7"]["month_end_cents"])
        self.assertEqual(without["v7"]["remaining_cents"], 84000)

    def test_negative_remaining_distinguishes_legacy_zero_floor(self):
        self.db.execute("UPDATE accounts SET current_balance_cents=20000")
        result = self.report()
        self.assertEqual(result["delta_checks_cents"]["remaining"]["zero_floor"], -10000)
        self.assertEqual(result["v6"]["total_cents"], 0)
        self.assertEqual(result["v7"]["remaining_cents"], -10000)

    def test_last_day_cycle_is_due_this_month_only_in_new_calendar(self):
        self.db.execute("UPDATE accounts SET balance_as_of='2027-01-31'")
        self.db.execute("INSERT INTO cycle_reserves(cycle_month,label,amount_cents,kind) "
                        "VALUES('2027-01','Fee',1500,'planned_commitment')")
        result = self.report(as_of=date(2027, 1, 31), covered_until=date(2027, 3, 1))
        self.assertEqual(result["delta_checks_cents"]["month_end_debits"], {"cycle": -1500})

    def test_replay_diagnoses_drivers_without_financial_details(self):
        self.recurring("Private service", -15321, day=1)
        # Isolate the recurrence from the ordering of synthetic amount aliases.
        self.db.execute("UPDATE settings SET value='0' WHERE key='safety_reserve_cents'")
        report = replay.replay(self.offline_backup(), date(2027, 1, 1))
        self.assertEqual(report["daily_balances"], "checked")
        self.assertEqual(report["drivers"]["month_end_debits"], ["recurring"])
        self.assertEqual(report["drivers"]["remaining"], ["recurring"])
        self.assertNotRegex(json.dumps(report), "Private|[0-9]")

    def test_synthetic_amount_order_can_create_a_floor_effect(self):
        self.assertEqual(self.report()["delta_checks_cents"]["remaining"]["zero_floor"], 0)
        synthetic = replay.replay(self.offline_backup(), date(2027, 1, 1))
        self.assertIn("zero_floor", synthetic["drivers"]["remaining"])

    def test_corrupted_legacy_totals_and_mid_month_balance_block(self):
        original = reader.build_v6_daily_trajectory
        for field, status in [("remaining", "unexplained_remaining_delta"),
                              ("low", "unexplained_low_delta"),
                              ("middle", "unexplained_daily_balance"),
                              ("date", "inconsistent_horizon")]:
            def faulty(*args, **kwargs):
                result = original(*args, **kwargs)
                legacy = result["scenarios"]["realistic"]
                if field == "remaining":
                    result["safe_to_spend"]["total_cents"] += 1
                elif field == "low":
                    legacy["low_point"]["balance_cents"] -= 1
                elif field == "middle":
                    legacy["timeline"][10]["balance_cents"] += 1
                else:
                    legacy["timeline"][10]["date"] = legacy["timeline"][9]["date"]
                return result
            with self.subTest(field=field), patch.object(reader, "build_v6_daily_trajectory", faulty):
                self.assertEqual(self.report(), {"status": status, "review_ids": []})

    def test_in_day_overdraft(self):
        self.db.execute("UPDATE accounts SET current_balance_cents=10000")
        self.plan("Charge", -16000, 10)
        self.plan("Salary", 30000, 10, "salary")
        r = self.report(daily_cents=0)
        self.assertEqual(r["v7"]["low_cents"], -6000)
        self.assertEqual(r["v7"]["first_overdraft"], "2027-01-10")
        self.assertEqual(r["v7_minus_v6_cents"]["low"], -16000)
        self.assertEqual(r["delta_checks_cents"]["low"], {
            "scheduled_flows": 0, "living": 0, "intraday": -16000})
        self.assertEqual(r["v7_minus_v6_cents"]["month_end"], 0)

    def test_bridge_distinguishes_today_and_overdue_items(self):
        self.plan("Today", -1500, 1)
        self.plan("Income today", 30000, 1, "salary")
        self.db.execute("INSERT INTO planned_transactions(account_id,due_date,label,amount_cents)"
                        " VALUES(1,'2026-12-30','Outstanding',-2500)")
        report = self.report()
        self.assertEqual(report["month_end_bridge_cents"],
                         {"credits": 30000, "debits": -4000, "living": -46500})
        self.assertEqual(report["v7_minus_v6_cents"]["month_end"], -20500)

    def test_cli_no_amounts_by_default_and_no_implicit_attestation(self):
        args = ["--db", str(self.path), "--account-id", "1", "--as-of", "2027-01-01",
                "--daily-cents", "1500"]
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(args), 1)
        self.assertEqual(json.loads(output.getvalue()), {"status": "unreconciled"})
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(args + ["--covered-until", "2027-01-31", "--reconciled"]), 0)
        self.assertEqual(json.loads(output.getvalue()),
                         {"status": "available", "comparison": "same_account_and_horizon"})

    def test_unconfirmed_salary_not_inferred_from_recurring_history(self):
        self.recurring("Unverified salary", 300000, 28, kind="salary")
        r = self.report()
        self.assertEqual(r["v7"]["month_end_cents"], r["v7"]["month_end_without_credits_cents"])

    def test_savings_and_investments_are_not_consumption(self):
        self.plan("Investment", -10000, 4, "investment")
        self.plan("Savings", -15000, 4, "saving")
        self.booked("Personal transfer", -1500, "Transfert interne")
        r = self.report()
        self.assertEqual(r["variable_posting_ids"], [])
        self.assertEqual(r["v7"]["outflows_by_kind_cents"], {"investment": 10000, "saving": 15000})
        self.assertEqual(r["v7"]["living_cents"], 46500)
