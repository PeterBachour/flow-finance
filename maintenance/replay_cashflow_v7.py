"""Build a synthetic V6/V7 structural replay in RAM from one closed local backup."""
from __future__ import annotations

import argparse
import getpass
import json
import re
import sqlite3
import sys
import warnings
from contextlib import closing, contextmanager
from datetime import date, timedelta
from pathlib import Path

from app.cashflow_v7_sqlite import ReviewRequired, _compare, _snapshot
from app.commitment_engine import _status_for
from app.financial_engine_v2 import VALID_RECURRING_STATUSES
from app.safe_to_spend import RECURRING_STALE_DAYS, STALE_BALANCE_DAYS
from app.spending_classification import VARIABLE_CATEGORIES, normalize


# Never copy a database, its SQL definitions, arbitrary text, documents or settings.
# Only columns needed by the two readers with an explicit horizon are projected.
FIELDS = {
    "accounts": "id is_active include_in_safe_to_spend currency current_balance_cents balance_as_of",
    "planned_transactions": "id account_id due_date label amount_cents kind status certainty",
    "transactions": ("id account_id booking_date label amount_cents category transaction_type "
                     "status is_internal_transfer exclude_from_analytics"),
    "planned_transaction_matches": "planned_transaction_id transaction_id",
    "recurring_transactions": ("id account_id label amount_cents category kind day_of_month "
                               "usual_day frequency next_occurrence next_expected_date last_seen_date "
                               "is_active detection_status validation_status certainty source_type "
                               "tolerance_cents"),
    "cycle_reserves": "id cycle_month label amount_cents kind status source_status",
}
ENUMS = {
    "currency": {"EUR"},
    "category": VARIABLE_CATEGORIES | {"Épargne", "Investissement", "Transfert interne"},
    "kind": {"salary", "structuring_income", "income", "transfer", "saving", "investment",
             "commitment", "exceptional", "refund", "replacement", "safety_reserve",
             "planned_commitment"},
    "status": {"active", "planned", "matched", "confirmed"},
    "transaction_type": {"INCOME", "REFUND", "TRANSFER", "SAVING", "INVESTMENT"},
    "source_status": {"confirmed"},
    "certainty": {"confirmed"},
    "frequency": {"weekly", "monthly", "quarterly", "yearly"},
    "detection_status": {"accepted", "rejected"},
    "validation_status": {"active", "confirmed", "validated", "accepted"},
    "source_type": {"history", "auto", "detected"},
}
LINKS = {"account_id": "accounts", "transaction_id": "transactions",
         "planned_transaction_id": "planned_transactions"}


def _shift(day):
    # Identical calendar across the supported range, including leap days.
    if not 2000 <= day.year <= 2071:
        raise ReviewRequired("unsupported_date")
    return day.replace(year=day.year + 28)


def _read_observation(as_of, *, local_today=None):
    """Local terminal only. Never take a balance from argv, environment or a pipe."""
    if not sys.stdin.isatty():
        raise ReviewRequired("terminal_required")
    try:
        print("Compte suivi dans Flow. Date du solde comptabilisé (AAAA-MM-JJ) ",
              end="", file=sys.stderr, flush=True)
        observed = date.fromisoformat(input().strip())
        if observed != as_of or observed > (local_today or date.today()):
            raise ReviewRequired("observation_date_mismatch")
        with warnings.catch_warnings():
            # Abort before getpass can fall back to an echoed prompt.
            warnings.simplefilter("error", getpass.GetPassWarning)
            raw = getpass.getpass("Solde comptabilisé en euros, sans espaces (saisie masquée) ")
        match = re.fullmatch(r"(-?)([0-9]{1,12})(?:[.,]([0-9]{1,2}))?", raw.strip())
        if not match:
            raise ReviewRequired("invalid_observation")
        sign, euros, cents = match.groups()
        value = int(euros) * 100 + int((cents or "").ljust(2, "0"))
        return observed, -value if sign else value
    except (EOFError, KeyboardInterrupt, getpass.GetPassWarning, OSError):
        raise ReviewRequired("observation_cancelled") from None
    except ValueError:
        raise ReviewRequired("invalid_observation") from None


def _observed_accounts(rows, keys, observation):
    observed, amount = observation
    for row in rows:
        record = dict(zip(keys, row))
        if record["is_active"] == record["include_in_safe_to_spend"] == 1:
            record["balance_as_of"] = observed.isoformat()
            record["current_balance_cents"] = amount
        yield tuple(record[k] for k in keys)


def _review_manual(source, account, as_of):
    """Resolve one previously identified monthly debit, for this run only."""
    cursor = source.cursor()
    cursor.row_factory = sqlite3.Row
    rows = cursor.execute("""
        SELECT id,frequency,source_type,validation_status FROM recurring_transactions
        WHERE account_id=? AND is_active=1 AND amount_cents<0
          AND lower(detection_status)='manual'
    """, (account,)).fetchall()
    if len(rows) != 1 or rows[0]["frequency"] != "monthly":
        raise ReviewRequired("manual_review_unavailable")
    row = rows[0]
    if (row["validation_status"] not in VALID_RECURRING_STATUSES
            or (row["source_type"] or "").lower() in {"history", "auto", "detected"}):
        raise ReviewRequired("manual_review_unavailable")
    if not sys.stdin.isatty():
        raise ReviewRequired("terminal_required")
    print("Débit mensuel manuel identifié. Simulation uniquement.\n"
          "Première échéance encore due (AAAA-MM-JJ, ce mois ou le suivant),\n"
          "FIN si la série est terminée sans impayé, Entrée en cas de doute ", end="",
          file=sys.stderr, flush=True)
    try:
        answer = input().strip()
    except (EOFError, KeyboardInterrupt):
        raise ReviewRequired("manual_review_cancelled") from None
    if not answer:
        raise ReviewRequired("manual_review_cancelled")
    if answer.upper() == "FIN":
        return row["id"], None
    try:
        due = date.fromisoformat(answer)
    except ValueError:
        raise ReviewRequired("invalid_manual_date") from None
    offset = 12 * (due.year - as_of.year) + due.month - as_of.month
    if answer != due.isoformat() or offset not in (0, 1):
        raise ReviewRequired("invalid_manual_date")
    return row["id"], due


def _reviewed_rows(rows, keys, decision):
    row_id, due = decision
    for row in rows:
        record = dict(zip(keys, row))
        if record["id"] == row_id:
            if due is None:
                record.update(is_active=0, detection_status="rejected")
            else:
                record.update(detection_status="accepted", next_occurrence=due.isoformat())
        yield tuple(record[k] for k in keys)


def _populate(source, target, *, observation=None, decision=None):
    aliases = {}

    def alias(namespace, value):
        mapping = aliases.setdefault(namespace, {})
        return mapping.setdefault(value, len(mapping) + 1)

    def mask(table, key, value):
        if value is None:
            return None
        if key == "label":
            label = normalize(value)
            return f"F{alias('labels', label):09d}" if label else ""
        if key in ENUMS:
            if key == "transaction_type":
                value = normalize(value)
            if key in {"source_type", "detection_status"}:
                value = value.lower() if value else ""
                if not value:
                    return None
            return value if value in ENUMS[key] else "other"
        if key == "cycle_month":
            return _shift(date.fromisoformat(value + "-01")).strftime("%Y-%m")
        if key in {"booking_date", "balance_as_of", "due_date", "next_expected_date",
                   "next_occurrence", "last_seen_date"}:
            return _shift(date.fromisoformat(value)).isoformat() if value else None
        if type(value) is not int:
            raise ValueError
        if key == "id" or key in LINKS:
            return 50000 + alias(LINKS.get(key, table), value)
        if key.endswith("_cents"):
            if not value:
                return 0
            # Preserve sign and exact equality, never ratios or the original scale.
            amount = 1000 + 137 * alias("money", abs(value))
            return amount if value > 0 else -amount
        if key in {"day_of_month", "usual_day"} and 1 <= value <= 31:
            return value
        if key in {"is_active", "include_in_safe_to_spend", "is_internal_transfer",
                   "exclude_from_analytics"} and value in (0, 1):
            return value
        raise ValueError

    tables = {r[0] for r in source.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if not (set(FIELDS) - {"cycle_reserves"} | {"settings"}) <= tables:
        raise ReviewRequired("unsupported_schema")
    for table, names in FIELDS.items():
        if table not in tables:
            continue
        keys = names.split()
        present = {r[1] for r in source.execute(f"PRAGMA table_info({table})")}
        if table == "cycle_reserves" and "account_id" in present:
            keys.append("account_id")
        if not set(keys) <= present:
            raise ReviewRequired("unsupported_schema")
        columns = ",".join(keys)
        target.execute(f"CREATE TABLE {table} ({columns})")
        order = " ORDER BY id" if "id" in keys else ""
        rows = source.execute(f"SELECT {columns} FROM {table}{order}")
        if table == "accounts" and observation is not None:
            rows = _observed_accounts(rows, keys, observation)
        if table == "recurring_transactions" and decision is not None:
            rows = _reviewed_rows(rows, keys, decision)
        values = (tuple(mask(table, k, v) for k, v in zip(keys, row)) for row in rows)
        target.executemany(f"INSERT INTO {table} VALUES ({','.join('?' for _ in keys)})", values)
    target.execute("CREATE TABLE settings (key, value)")
    row = source.execute("SELECT value FROM settings WHERE key='safety_reserve_cents'").fetchone()
    if row:
        target.execute("INSERT INTO settings VALUES ('safety_reserve_cents', ?)",
                       (mask("settings", "amount_cents", int(row[0])),))
    target.commit()
    target.execute("PRAGMA query_only=ON")


def _simulate(db, today, *, on_checked=None):
    rows = db.execute("SELECT id,balance_as_of FROM accounts "
                      "WHERE is_active=1 AND include_in_safe_to_spend=1").fetchall()
    if len(rows) != 1:
        raise ReviewRequired("account_scope")
    account, observed = rows[0]
    if not observed:
        raise ReviewRequired("missing_balance_date")
    age = (today - date.fromisoformat(observed)).days
    if age < 0:
        raise ReviewRequired("future_balance")
    if age > STALE_BALANCE_DAYS:
        raise ReviewRequired("stale_balance")
    # Assumptions only for the artificial scenario. No real balance is certified.
    snapshot = _snapshot(db, account_id=account, as_of=today, daily_cents=1500,
                         covered_until=today + timedelta(days=365), reconciled=True,
                         distinct_plans=())
    report = _compare(db, snapshot)
    if report["comparison"] != "same_account_and_horizon":
        raise ReviewRequired(report["comparison"])
    if on_checked is not None:
        on_checked(snapshot)  # Only the masked snapshot, after both engines agreed on scope.
    return {"status": "compared", "bridge": "balanced",
            "daily_balances": "checked",
            "drivers": {metric: sorted(k for k, v in effects.items() if v)
                        for metric, effects in report["delta_checks_cents"].items()},
            "differences": [k for k, v in report["v7_minus_v6_cents"].items() if v],
            "components": [k for k, v in report["month_end_bridge_cents"].items() if v]}


def _check_recurrences(source, account, as_of):
    """Count all blockers on the eligible account without selecting amounts or labels."""
    reasons = {"detection_pending": 0, "missing_last_seen": 0, "invalid_last_seen": 0,
               "stale_last_seen": 0, "validation_required": 0, "manual_review": 0}
    blocked = long_cycle = 0
    cursor = source.cursor()
    cursor.row_factory = sqlite3.Row
    for row in cursor.execute("""
        SELECT is_active,detection_status,source_type,last_seen_date,validation_status,frequency
        FROM recurring_transactions
        WHERE account_id=? AND is_active=1 AND amount_cents<0
    """, (account,)):
        status, _ = _status_for(row, as_of)
        if status == "rejected":
            continue
        invalid = row["validation_status"] not in VALID_RECURRING_STATUSES
        if status == "confirmed" and not invalid:
            continue
        blocked += 1
        if status == "probable":
            manual = (row["detection_status"] or "").lower() == "manual"
            reasons["manual_review" if manual else "detection_pending"] += 1
        elif status == "stale":
            if not row["last_seen_date"]:
                reasons["missing_last_seen"] += 1
            else:
                try:
                    date.fromisoformat(row["last_seen_date"])
                except ValueError:
                    reasons["invalid_last_seen"] += 1
                else:
                    reasons["stale_last_seen"] += 1
                    if row["frequency"] in {"quarterly", "yearly"}:
                        long_cycle += 1
        if invalid:
            reasons["validation_required"] += 1
    return {"status": "unverified_recurrence" if blocked else "recurrences_clear",
            "blocked": blocked, "reasons": reasons, "threshold_days": RECURRING_STALE_DAYS,
            "stale_quarterly_or_yearly": long_cycle}


def _backup_path(path):
    """Only independent, closed backups. No migrations, WAL recovery or disk temp files."""
    if not re.fullmatch(r"flow-\d{8}-\d{6}-\d{6}\.db", path.name) or path.is_symlink():
        raise ReviewRequired("backup_required")
    path = path.resolve(strict=True)
    if not path.is_file() or path.stat().st_nlink != 1 or any(
            Path(str(path) + suffix).exists() for suffix in ("-wal", "-shm", "-journal")):
        raise ReviewRequired("closed_backup_required")
    return path


@contextmanager
def closed_backup(path):
    uri = _backup_path(path).as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as source:
        source.execute("PRAGMA trusted_schema=OFF")
        source.execute("PRAGMA temp_store=MEMORY")
        source.execute("PRAGMA query_only=ON")
        if source.execute("PRAGMA quick_check").fetchone() != ("ok",):
            raise ReviewRequired("integrity_error")
        yield source


def replay(path: Path, as_of: date, *, observe_balance=False, check_recurrences=False,
           review_manual=False, on_checked=None) -> dict:
    summary = {"mode": "synthetic_only"}
    if check_recurrences:
        summary["mode"] = "recurrence_check"
    try:
        _backup_path(path)
        with closing(sqlite3.connect(":memory:")) as target:
            target.row_factory = sqlite3.Row
            target.execute("PRAGMA temp_store=MEMORY")
            with closed_backup(path) as source:
                observation = None
                decision = None
                if observe_balance or check_recurrences or review_manual:
                    rows = source.execute("SELECT id,balance_as_of,currency FROM accounts "
                                          "WHERE is_active=1 AND include_in_safe_to_spend=1").fetchall()
                    if len(rows) != 1:
                        raise ReviewRequired("account_scope")
                    account, previous, currency = rows[0]
                    if currency != "EUR":
                        raise ReviewRequired("unsupported_currency")
                    stale = previous and (as_of - date.fromisoformat(previous)).days > STALE_BALANCE_DAYS
                    if stale:
                        summary["backup_status"] = "stale_balance"
                    if observe_balance and not stale:
                        raise ReviewRequired("stale_backup_required")
                    diagnosis = _check_recurrences(source, account, as_of)
                    if check_recurrences:
                        return {**summary, "mode": "recurrence_check", **diagnosis}
                    if review_manual and diagnosis["blocked"] == diagnosis["reasons"]["manual_review"] == 1:
                        decision = _review_manual(source, account, as_of)
                        summary["manual_schedule"] = "reviewed_for_simulation"
                    elif diagnosis["blocked"]:
                        return {**summary, "mode": "recurrence_check", **diagnosis}
                    elif review_manual:
                        raise ReviewRequired("manual_review_unavailable")
                    if observe_balance:
                        observation = _read_observation(as_of)
                        summary["mode"] = "synthetic_with_local_observation"
                _populate(source, target, observation=observation, decision=decision)
                del observation
            options = {"on_checked": on_checked} if on_checked is not None else {}
            summary.update(_simulate(target, _shift(as_of), **options))
    except ReviewRequired as exc:
        summary["status"] = exc.args[0]
    except (OSError, sqlite3.Error):
        summary["status"] = "backup_read_error"
    except (TypeError, AttributeError, IndexError, KeyError, ValueError, OverflowError):
        summary["status"] = "invalid_source_data"
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backup", required=True, type=Path)
    parser.add_argument("--as-of", required=True, type=date.fromisoformat)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--observe-balance", action="store_true",
                       help="Enter a new same-day bank observation locally for a stale backup. "
                       "Only the synthetic scenario changes.")
    modes.add_argument("--check-recurrences", action="store_true",
                       help="Count recurring debit blockers without prompting or projecting.")
    parser.add_argument("--review-manual", action="store_true",
                        help="Review one identified manual monthly debit for this simulation only.")
    args = parser.parse_args(argv)
    if args.review_manual and args.check_recurrences:
        parser.error("--review-manual and --check-recurrences cannot be combined")
    report = replay(args.backup, args.as_of, observe_balance=args.observe_balance,
                    check_recurrences=args.check_recurrences, review_manual=args.review_manual)
    print(json.dumps(report, sort_keys=True))
    return 0 if report["status"] in {"compared", "recurrences_clear"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
