"""Run inside the isolated CI images via docker compose run/exec -T python -."""
import hashlib
import os
import shutil
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import httpx

from app import db
from app.version import VERSION

LEGACY = "6.6.10"
DATA = Path("/data/synthetic.sqlite")
ARCHIVE = Path("/backup")
ORIGIN = "http://127.0.0.1:8010"
MARKER = "Synthetic V7 only"
PROFILE = "--profile" in sys.argv


def verify_account_count(conn):
    count = conn.execute("SELECT count(*) FROM accounts").fetchone()[0]
    assert (count > 0 if PROFILE else count == 2)


def seed():
    assert VERSION == LEGACY and not DATA.exists()
    from app.imports import ensure_import_schema
    from app.notion_import import SOURCE_REVISION

    db.init_db()
    with db.connection() as conn:
        ensure_import_schema(conn)
        # V6 skips its bundled Notion bootstrap for an already initialized revision.
        conn.execute("UPDATE settings SET value=? WHERE key='notion_source_revision'", (SOURCE_REVISION,))
        conn.executescript("""
            INSERT INTO accounts(name,current_balance_cents,balance_as_of,include_in_safe_to_spend)
            VALUES ('Synthetic current',12345,'2025-01-31',1),('Synthetic savings',5400,'2025-02-01',0);
            UPDATE categories SET group_name='custom' WHERE name='Salaire';
            INSERT INTO transactions(account_id,booking_date,amount_cents,label)
            VALUES (1,'2025-01-12',-420,'Synthetic debit'),(2,'2025-01-18',500,'Synthetic credit');
            INSERT INTO planned_transactions(account_id,due_date,amount_cents,label)
            VALUES (1,'2025-02-02',-800,'Synthetic plan');
            INSERT INTO recurring_transactions(account_id,label,amount_cents,day_of_month)
            VALUES (1,'Synthetic recurring',-300,3);
            INSERT INTO budgets(month) VALUES ('2025-01');
            INSERT INTO budget_lines(budget_id,category,planned_cents) VALUES (1,'Loisirs',700);
            INSERT INTO financial_goals(name,target_cents) VALUES ('Synthetic goal',50000);
            INSERT INTO imports(account_id,filename,source_type,status)
            VALUES (1,'synthetic.csv','csv','completed');
            INSERT INTO transaction_import_meta(transaction_id,import_id,fingerprint,normalized_label,raw_payload)
            VALUES (1,1,'CI_PRIVATE_HASH','CI_PRIVATE_LABEL','CI_PRIVATE_PAYLOAD');
            INSERT INTO settings(key,value) VALUES ('CI_PRIVATE_SETTING','CI_PRIVATE_VALUE');
        """)


def read(path):
    conn = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    assert conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
    assert not conn.execute("PRAGMA foreign_key_check").fetchall()
    assert not conn.execute("SELECT 1 FROM notion_import_runs").fetchone()
    return conn


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save():
    from maintenance.backup_flow_database import create_backup

    original = digest(DATA)
    with closing(read(DATA)) as conn:
        verify_account_count(conn)
    assert create_backup(DATA, ARCHIVE)["status"] == "dry_run"
    result = create_backup(DATA, ARCHIVE, apply=True)
    backup = Path(result["destination"])
    assert result["integrity"] == "ok" and digest(DATA) == original
    assert backup.stat().st_mode & 0o777 == 0o600
    with closing(read(DATA)) as source, closing(read(backup)) as copy:
        assert list(source.iterdump()) == list(copy.iterdump())
    (ARCHIVE / "sha256").write_text(digest(backup))


def archive():
    backup, = ARCHIVE.glob("flow-*.db")
    assert digest(backup) == (ARCHIVE / "sha256").read_text()
    return backup


def restore():
    backup = archive()
    # Prove rollback starts from the saved V6 state, not the modified V7 ledger.
    with closing(read(Path("/migrated/synthetic.sqlite"))) as migrated:
        assert migrated.execute("SELECT count(*) FROM accounts WHERE name=?", (MARKER,)).fetchone() == (1,)
    with backup.open("rb") as src, DATA.open("xb") as dst:
        shutil.copyfileobj(src, dst)
    assert digest(DATA) == digest(backup)
    with closing(read(DATA)) as conn:
        verify_account_count(conn)


def compare(phase):
    with closing(read(archive())) as old, closing(read(DATA)) as current:
        tables = old.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        for (table,) in tables:
            if table == "sqlite_sequence":
                continue
            fields = ",".join(f'"{r[1]}"' for r in old.execute(f'PRAGMA table_info("{table}")'))
            sql = f'SELECT {fields} FROM "{table}"'
            expected = old.execute(sql + " ORDER BY rowid").fetchall()
            if phase == "restart" and table == "accounts":
                sql += " WHERE name != 'Synthetic V7 only'"
            assert current.execute(sql + " ORDER BY rowid").fetchall() == expected, table
        assert ("statement_balance_date" in {r[1] for r in current.execute("PRAGMA table_info(imports)")}) == (phase != "rollback")
        seq = dict(old.execute("SELECT name,seq FROM sqlite_sequence"))
        if phase == "rollback":
            # Historical V6 consumes one sequence value per default on each startup.
            seq["categories"] += old.execute("SELECT COUNT(*) FROM categories").fetchone()[0]
            assert old.execute("SELECT sql FROM sqlite_master ORDER BY name").fetchall() == current.execute(
                "SELECT sql FROM sqlite_master ORDER BY name").fetchall()
        if phase == "restart":
            seq["accounts"] += 1
        assert dict(current.execute("SELECT name,seq FROM sqlite_sequence")) == seq
        print(f"{phase}: {len(tables)} legacy tables checked, integrity and sequences OK")


def probe(phase):
    legacy = phase in ("legacy", "rollback")
    assert (VERSION == LEGACY) == legacy
    with httpx.Client(base_url=ORIGIN, trust_env=False, timeout=10) as client:
        assert client.get("/api/health").json() == {"status": "ok", "version": VERSION}
        if PROFILE:
            with closing(read(DATA if phase == "legacy" else archive())) as conn:
                expected = conn.execute("SELECT id,current_balance_cents,balance_as_of FROM accounts "
                                        "WHERE is_active=1 ORDER BY id").fetchall()
                assert expected
        else:
            expected = [(1, 12345, "2025-01-31"), (2, 5400, "2025-02-01")]
        if not legacy:
            assert client.get("/api/accounts").status_code == 401
            client.auth = ("flow", os.environ["FLOW_PASSWORD"])
            client.headers["Origin"] = ORIGIN
            dashboard = client.get("/api/v7/dashboard", params={"account_id": expected[0][0]})
            assert dashboard.raise_for_status().json()["balance_cents"] == expected[0][1]
        accounts = client.get("/api/accounts").raise_for_status().json()
        assert len(accounts) == len(expected) + int(phase == "restart")
        assert [(a["id"], a["current_balance_cents"], a["balance_as_of"])
                for a in accounts[:len(expected)]] == expected
        if phase != "legacy":
            compare(phase)
        if phase == "candidate":
            assert client.post("/api/accounts", json={"name": MARKER}).status_code == 201
        if phase == "restart":
            assert accounts[-1]["name"] == MARKER
        print(f"{phase}: HTTP {VERSION}, {len(accounts)} accounts OK")


if __name__ == "__main__":
    if not __debug__ or os.getenv("FLOW_MIGRATION_TEST") != "1" or db.DB_PATH != DATA:
        raise SystemExit("Synthetic Compose environment required")
    phase = sys.argv[1]
    if sys.argv[2:] not in (["--apply"], ["--apply", "--profile"]):
        raise SystemExit("Explicit --apply required")
    if phase in ("seed", "save", "restore"):
        {"seed": seed, "save": save, "restore": restore}[phase]()
        print(phase, "OK")
    elif phase in ("legacy", "candidate", "restart", "rollback"):
        probe(phase)
    else:
        raise SystemExit("Unknown phase")
