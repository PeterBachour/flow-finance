"""Compare V6 and V7 on a specified SQLite copy. No default path or writes."""
import argparse
import json
import sqlite3
from datetime import date
from pathlib import Path

from app.cashflow_v7_sqlite import compare_database


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, type=Path, help="Existing isolated SQLite copy")
    parser.add_argument("--account-id", required=True, type=int)
    parser.add_argument("--as-of", required=True, type=date.fromisoformat)
    parser.add_argument("--daily-cents", required=True, type=int)
    parser.add_argument("--covered-until", type=date.fromisoformat,
                        help="Last day with a complete verified schedule (inclusive)")
    parser.add_argument("--reconciled", action="store_true",
                        help="Attest that the balance already includes all booked movements")
    parser.add_argument("--distinct-plans", action="append", nargs="+", type=int, default=[],
                        metavar="ID", help="Attest one entire group of separate legitimate plans "
                        "for this run only. Repeat for each verified group.")
    parser.add_argument("--details", action="store_true",
                        help="Include local amounts, dates and row IDs in stdout")
    args = parser.parse_args(argv)
    if args.account_id < 1 or args.daily_cents < 0:
        parser.error("Expected a positive account ID and nonnegative daily budget")
    try:
        report = compare_database(
            args.db, account_id=args.account_id, as_of=args.as_of,
            daily_cents=args.daily_cents, covered_until=args.covered_until,
            reconciled=args.reconciled,
            distinct_plans=tuple(tuple(group) for group in args.distinct_plans),
        )
    except (OSError, sqlite3.Error):
        report = {"status": "cannot_open_read_only"}
    summary = {k: report[k] for k in ("status", "comparison") if k in report}
    print(json.dumps(report if args.details else summary, sort_keys=True))
    return 0 if report.get("comparison") == "same_account_and_horizon" else 1


if __name__ == "__main__":
    raise SystemExit(main())
