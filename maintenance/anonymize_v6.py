"""Rebuild a private structural V6 fixture. Never clone or edit source pages."""
import argparse
import hashlib
import json
import os
import sqlite3
import sys
import tempfile
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

from app import db
from app.cashflow_v7_sqlite import ReviewRequired
from maintenance.replay_cashflow_v7 import closed_backup, _backup_path

ROOT = Path(__file__).resolve().parents[1]
DAY = date(2001, 1, 1)


def schema(conn, present=None):
    """Use only project DDL. The optional schema families match V6.6.10."""
    from app.alert_state import ensure_alert_schema
    from app.bulk_import import ensure_bulk_schema
    from app.data_intelligence import ensure_intelligence_schema
    from app.financial_routes import _ensure_recurring_intelligence_schema
    from app.import_identity import ensure_identity_schema
    from app.imports import ensure_import_schema
    from app.notion_import import _ensure_import_schema, SOURCE_REVISION
    from app.transfer_intelligence import ensure_transfer_schema
    from app.v2_migrations import ensure_v2_schema
    from app.v22_migrations import ensure_v22_schema
    from app.v3_migrations import ensure_v3_schema
    from app.v31_migrations import ensure_v31_schema
    from app.v32_migrations import ensure_v32_schema
    from app.v34_migrations import ensure_v34_schema
    from app.v36_migrations import ensure_v36_schema
    from app.v37_migrations import ensure_v37_schema
    from app.v410_routes import ensure_v410_schema
    from app.v48_routes import ensure_v48_schema
    from app.v49_routes import ensure_v49_schema

    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA temp_store=MEMORY")
    conn.executescript(db.SCHEMA)
    db._migrate_columns(conn)
    _ensure_import_schema(conn)
    ensure_import_schema(conn)
    # Only the empty in-memory template is modified. V7 must add this column itself.
    conn.execute("ALTER TABLE imports DROP COLUMN statement_balance_date")
    ensure_identity_schema(conn)
    for table, create in (
        ("paychecks", ensure_v2_schema), ("wealth_assets", ensure_v22_schema),
        ("activity_log", ensure_v3_schema), ("notification_preferences", ensure_v31_schema),
        ("forecast_scenarios", ensure_v32_schema), ("action_plan_status", ensure_v34_schema),
        ("planned_transaction_matches", ensure_v36_schema), ("merchant_aliases", ensure_v37_schema),
        ("goal_progress_history", ensure_v410_schema), ("recurring_review_state", ensure_v48_schema),
        ("monthly_closures", ensure_v49_schema), ("alert_state", ensure_alert_schema),
        ("bulk_import_batches", ensure_bulk_schema), ("recurring_occurrences", ensure_intelligence_schema),
        ("internal_transfer_matches", ensure_transfer_schema),
    ):
        if present is None or table in present:
            create(conn)
    if present is None:
        _ensure_recurring_intelligence_schema(conn)
    # Prevent legacy startup from bootstrapping its bundled Notion snapshot.
    conn.execute("UPDATE settings SET value=? WHERE key='notion_source_revision'", (SOURCE_REVISION,))
    conn.commit()


def tables(conn):
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def validate(src):
    if src.execute("SELECT 1 FROM sqlite_master WHERE type IN ('trigger','view')").fetchone():
        raise ValueError("unsupported schema")
    present = tables(src)
    with closing(sqlite3.connect(":memory:")) as allowed:
        schema(allowed)
        if present - tables(allowed) or not set(db.PROVENANCE_COLUMNS).union(
                {"categories", "settings", "budgets", "budget_lines", "goal_allocations",
                 "account_balance_history", "notion_import_runs"}).issubset(present):
            raise ValueError("unsupported tables")
        for table in present:
            # Only identifiers already matched against our trusted template reach SQL.
            pragma = f'PRAGMA table_xinfo("{table}")'
            columns = {r[1] for r in allowed.execute(pragma)}
            if any(r[6] or r[1] not in columns for r in src.execute(pragma)):
                raise ValueError("unsupported columns")
    if src.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("invalid links")
    return present


def rebuild(src, dest, present):
    """Only links, a few finite classes and signs survive. No raw fields or IDs."""
    src.row_factory = sqlite3.Row
    maps = {}
    counts = {}

    def copy(table, fields, generate, pk="id"):
        if table not in present:
            return
        maps[table] = {}
        for i, row in enumerate(src.execute(f"SELECT {pk},{fields} FROM {table} ORDER BY {pk}"), 1):
            values = generate(row, i)
            names = ",".join(values)
            params = ",".join("?" for _ in values)
            cur = dest.execute(f"INSERT INTO {table}({names}) VALUES({params})", tuple(values.values()))
            maps[table][row[pk]] = cur.lastrowid
        counts[table] = len(maps[table])

    def account(r):
        return maps["accounts"][r["account_id"]] if r["account_id"] is not None else None

    def money(r):
        return 500 if r["amount_cents"] > 0 else -500 if r["amount_cents"] < 0 else 0

    def day(i):
        return (DAY + timedelta(days=i % 365)).isoformat()

    def month(i):
        return f"{2000 + (i-1)//12:04d}-{1+(i-1)%12:02d}"

    def choice(value, options, default):
        return next((token for token in options.split() if value == token), default)

    def transaction(r, i):
        internal = int(r["is_internal_transfer"] == 1)
        kind = choice(r["transaction_type"], "expense income transfer refund reimbursement saving savings investment", "other")
        category = choice(r["category"], "Épargne Investissement Remboursement", None)
        destination = r["destination_account_id"]
        return dict(account_id=account(r), booking_date=day(i), amount_cents=money(r),
                    label=f"Operation {i}", transaction_type=kind, is_internal_transfer=internal,
                    destination_account_id=maps["accounts"][destination] if destination is not None else None,
                    category="Transfert interne" if internal else category)

    copy("accounts", "kind,is_active,include_in_safe_to_spend,balance_as_of IS NOT NULL AS dated",
         lambda r,i: dict(name=f"Compte test {i}", kind=choice(r["kind"], "checking savings joint cash loan investment", "other"),
                          current_balance_cents=10000+i, balance_as_of=day(i) if r["dated"] else None,
                          is_active=int(r["is_active"] == 1), include_in_safe_to_spend=int(r["include_in_safe_to_spend"] == 1)))
    if not dest.execute("SELECT 1 FROM accounts WHERE is_active=1").fetchone():
        raise ValueError("no active account")
    copy("transactions", "account_id,amount_cents,transaction_type,is_internal_transfer,destination_account_id,category",
         transaction)
    copy("account_balance_history", "account_id", lambda r,i: dict(
        account_id=account(r), balance_date=day(i), balance_cents=10000+i))
    for table in ("planned_transactions", "recurring_transactions"):
        def plan(r, i):
            timing = dict(due_date=day(i)) if table == "planned_transactions" else dict(day_of_month=1+i%28)
            return dict(account_id=account(r), label=f"Plan {i}", amount_cents=money(r),
                        kind=choice(r["kind"], "commitment income salary saving investment transfer expense", "other"), **timing)
        copy(table, "account_id,amount_cents,kind", plan)
    copy("budgets", "1", lambda r,i: dict(month=month(i)))
    copy("budget_lines", "budget_id", lambda r,i: dict(
        budget_id=maps["budgets"][r["budget_id"]], category=f"Poste {i}", planned_cents=500))
    copy("financial_goals", "1", lambda r,i: dict(name=f"Objectif {i}", target_cents=50000))
    copy("goal_allocations", "goal_id,account_id", lambda r,i: dict(
        goal_id=maps["financial_goals"][r["goal_id"]], account_id=account(r), amount_cents=500, allocated_on=day(i)))
    copy("imports", "account_id", lambda r,i: dict(
        account_id=account(r), filename=f"fixture-{i}.csv", source_type="csv", status="completed", quality_status="unverified"))
    copy("transaction_import_meta", "import_id", lambda r,i: dict(
        transaction_id=maps["transactions"][r["transaction_id"]], import_id=maps["imports"][r["import_id"]],
        fingerprint=f"fixture-{i}", normalized_label=f"Operation {i}", review_status="needs_review"), "transaction_id")
    copy("planned_transaction_matches", "planned_transaction_id,transaction_id", lambda r,i: dict(
        planned_transaction_id=maps["planned_transactions"][r["planned_transaction_id"]],
        transaction_id=maps["transactions"][r["transaction_id"]]))
    copy("internal_transfer_matches", "debit_transaction_id,credit_transaction_id", lambda r,i: dict(
        debit_transaction_id=maps["transactions"][r["debit_transaction_id"]],
        credit_transaction_id=maps["transactions"][r["credit_transaction_id"]], amount_cents=500, day_gap=0, confidence=0))
    copy("recurring_occurrences", "recurring_id,transaction_id,amount_cents", lambda r,i: dict(
        recurring_id=maps["recurring_transactions"][r["recurring_id"]],
        transaction_id=maps["transactions"][r["transaction_id"]], booking_date=day(i), amount_cents=money(r)))
    dest.commit()
    if dest.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or dest.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("invalid reconstruction")
    return counts


def anonymize(path):
    if path.drive.startswith("\\\\"):
        raise ValueError("local backup required")
    resolved = _backup_path(path)
    if resolved == db.DB_PATH.resolve() or resolved != path.absolute() or not resolved.stat().st_size:
        raise ValueError("invalid source")
    def fingerprint():
        with resolved.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").digest()
    before = fingerprint()
    with closed_backup(resolved) as src, closing(sqlite3.connect(":memory:")) as dest:
        present = validate(src)
        schema(dest, present)
        counts = rebuild(src, dest, present)
        result = dest.serialize()
    if _backup_path(path) != resolved or fingerprint() != before:
        raise ValueError("source changed")
    return result, counts


def publish(data, directory):
    if directory.drive.startswith("\\\\"):
        raise ValueError("local output required")
    directory = directory.resolve(strict=True)
    if directory.is_relative_to(ROOT) or not directory.is_dir():
        raise ValueError("unsafe destination")
    folder = Path(tempfile.mkdtemp(prefix="flow-v6-private-", dir=directory))
    path = folder / "fixture.sqlite"
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(path, flags, 0o600), "wb") as stream:
        stream.write(data)
    if path.read_bytes() != data:
        raise ValueError("incomplete export")
    return folder.name


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backup", required=True, type=Path)
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--output-dir", type=Path)
    target.add_argument("--rehearse", action="store_true")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    if args.apply and not (args.output_dir or args.rehearse):
        parser.error("--apply requires --output-dir or --rehearse")
    try:
        data, counts = anonymize(args.backup)
        report = {"status": "dry_run", "rebuilt": counts}
        if args.apply and args.output_dir:
            report.update(status="created", folder=publish(data, args.output_dir))
        elif args.apply and args.rehearse:
            from maintenance.rehearse_v6 import rehearse
            rehearse(data)
            report.update(status="rollback_verified")
        print(json.dumps(report))
        return 0
    except RuntimeError:
        print("Recette interrompue. Vérifier Git, le moteur Docker local et les volumes flow-private.", file=sys.stderr)
        return 2
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError, ReviewRequired):
        print("Opération interrompue. Vérifier la sauvegarde V6, le schéma et la destination privée.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
