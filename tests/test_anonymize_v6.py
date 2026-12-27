"""Synthetic V6 fixtures only. No path to an external database."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3

import pytest

from app import db
from app.notion_import import bootstrap_if_needed
from app.startup import initialize
from maintenance import anonymize_v6 as tool


@pytest.fixture
def backup(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "live.sqlite")
    path = tmp_path / "flow-20251231-235959-000001.db"
    with closing(sqlite3.connect(path)) as c:
        tool.schema(c)
        c.executescript("""
            INSERT INTO accounts(id,name,kind,current_balance_cents,balance_as_of,source_key,bank,is_active)
                VALUES (80,'SECRET_ACCOUNT','SECRET_KIND',987654321,'2025-03-19','SECRET_KEY','SECRET_BANK',1),
                       (70,'SECRET_CLOSED','savings',34567,NULL,NULL,NULL,0);
            INSERT INTO transactions(id,account_id,booking_date,amount_cents,label,category,transaction_type,is_internal_transfer)
                VALUES (444,80,'2025-03-19',-987654321,'SECRET_LABEL','SECRET_CAT','transfer',1),
                       (555,70,'2025-03-19',987654321,'SECRET_OTHER',NULL,'transfer',1);
            UPDATE transactions SET destination_account_id=70 WHERE id=444;
            INSERT INTO internal_transfer_matches(debit_transaction_id,credit_transaction_id,amount_cents,day_gap,confidence)
                VALUES(444,555,987654321,0,1);
            INSERT INTO recurring_transactions(id,account_id,label,amount_cents,day_of_month) VALUES(88,80,'SECRET_SERIES',-4321,17);
            INSERT INTO recurring_occurrences(recurring_id,transaction_id,booking_date,amount_cents)
                VALUES(88,444,'2025-03-19',-987654321);
            INSERT INTO planned_transactions(id,account_id,label,due_date,amount_cents) VALUES(101,80,'SECRET_PLAN','2025-03-19',-4321);
            INSERT INTO planned_transaction_matches(planned_transaction_id,transaction_id) VALUES(101,444);
            INSERT INTO imports(id,account_id,filename,source_type) VALUES(67,80,'SECRET_FILE.pdf','pdf');
            INSERT INTO transaction_import_meta(transaction_id,import_id,fingerprint,normalized_label,raw_payload)
                VALUES(444,67,'SECRET_HASH','SECRET_NORMALIZED',X'5345435245545F424C4F42');
            INSERT INTO settings VALUES('SECRET_TOKEN','SECRET_VALUE');
            INSERT INTO bulk_import_batches(id,account_id) VALUES(93,80);
            INSERT INTO bulk_import_documents(batch_id,filename,file_hash,document_type,payload_json)
                VALUES(93,'SECRET_PDF','SECRET_SHA','statement','SECRET_JSON');
            INSERT INTO notion_import_runs(mode,status,stats_json) VALUES('manual','completed','SECRET_STATS');
            INSERT INTO categories(name) VALUES('SECRET_NAME');
            INSERT INTO activity_log(event_type,title) VALUES('test','SECRET_DELETED');
            DELETE FROM activity_log;
        """)
    return path


def test_private_rebuild(backup, tmp_path, capsys, monkeypatch):
    before = backup.read_bytes()
    mtime = backup.stat().st_mtime_ns
    args = ["--backup", str(backup), "--output-dir", str(tmp_path)]
    assert tool.main(args) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "dry_run"
    assert list(tmp_path.iterdir()) == [backup]
    assert tool.main(args + ["--apply"]) == 0
    result = capsys.readouterr()
    assert "SECRET" not in result.out + result.err and str(backup) not in result.out
    path = tmp_path / json.loads(result.out)["folder"] / "fixture.sqlite"
    assert path.is_file()
    if os.name == "posix":
        assert path.stat().st_mode & 0o777 == 0o600
        assert path.parent.stat().st_mode & 0o777 == 0o700
    assert b"SECRET" not in path.read_bytes() and b"2025-03-19" not in path.read_bytes()
    with closing(sqlite3.connect(path)) as c:
        assert c.execute("SELECT id,account_id,amount_cents FROM transactions ORDER BY id").fetchall() == [
            (1,2,-500), (2,1,500)]
        assert c.execute("SELECT id,name,current_balance_cents FROM accounts WHERE is_active=1").fetchone() == (
            2, "Compte test 2", 10002)
        assert c.execute("SELECT destination_account_id FROM transactions WHERE id=1").fetchone() == (1,)
        assert c.execute("SELECT debit_transaction_id,credit_transaction_id FROM internal_transfer_matches").fetchone() == (1,2)
        assert c.execute("SELECT import_id,transaction_id,raw_payload FROM transaction_import_meta").fetchone() == (1,1,None)
        assert not c.execute("SELECT 1 FROM bulk_import_documents").fetchall()
        assert "statement_balance_date" not in {r[1] for r in c.execute("pragma table_info(imports)")}
        assert not c.execute("PRAGMA foreign_key_check").fetchall()
    monkeypatch.setattr(db, "DB_PATH", path)
    assert bootstrap_if_needed() is None
    initialize()
    initialize()
    with db.connection() as c:
        assert c.execute("SELECT COUNT(*) FROM notion_import_runs").fetchone()[0] == 0
        assert c.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 2
        assert "statement_balance_date" in {r[1] for r in c.execute("pragma table_info(imports)")}
        assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not c.execute("PRAGMA foreign_key_check").fetchall()
    assert backup.read_bytes() == before and backup.stat().st_mtime_ns == mtime


@pytest.mark.parametrize("bad", ["live", "name", "wal", "shm", "journal", "unknown", "column", "view", "v7", "corrupt"])
def test_refuse_without_output(backup, bad, monkeypatch, capsys):
    sql = {"unknown":"CREATE TABLE SECRET_DATA(id INTEGER)",
           "column":"ALTER TABLE accounts ADD COLUMN SECRET_COLUMN TEXT",
           "view":"CREATE VIEW SECRET_VIEW AS SELECT * FROM accounts",
           "v7":"ALTER TABLE imports ADD COLUMN statement_balance_date TEXT"}
    if bad == "live":
        monkeypatch.setattr(db, "DB_PATH", backup)
    elif bad == "name":
        backup = backup.rename(backup.with_name("not-a-backup.sqlite"))
    elif bad == "corrupt":
        backup.write_bytes(b"SECRET_INVALID")
    elif bad in sql:
        with closing(sqlite3.connect(backup)) as c:
            c.execute(sql[bad])
    else:
        Path(str(backup)+"-"+bad).touch()
    before = backup.read_bytes()
    assert tool.main(["--backup",str(backup),"--apply","--output-dir",str(backup.parent)]) == 2
    assert not list(backup.parent.glob("flow-v6-private-*"))
    assert backup.read_bytes() == before
    output = capsys.readouterr()
    assert "SECRET" not in output.out + output.err and str(backup) not in output.err


def test_no_source_to_runner(backup, monkeypatch):
    from maintenance import rehearse_v6
    received = []
    monkeypatch.setattr(rehearse_v6, "rehearse", received.append)
    args = ["--backup",str(backup),"--rehearse"]
    assert tool.main(args) == 0 and not received
    assert tool.main(args + ["--apply"]) == 0
    assert len(received) == 1 and b"SECRET" not in received[0]
    assert received[0].startswith(b"SQLite format 3")


def test_rehearsal_uses_private_stdin_and_cleans_up(backup, monkeypatch):
    """Inspect orchestration and simulate a failed candidate, without a daemon."""
    from maintenance import rehearse_v6 as runner
    from types import SimpleNamespace
    import subprocess

    calls = []

    def fake_run(cmd, **kwargs):
        if cmd[0] == "git":
            return SimpleNamespace(stdout=b"" if cmd[1] == "status" else b"fixture")
        assert cmd[:3] == ["docker", "--host", runner.HOST]
        assert str(backup) not in str(cmd)
        assert b"SECRET_" not in kwargs["input"]
        assert "--volume" not in cmd and "--publish" not in cmd
        calls.append((cmd, kwargs["input"]))
        if cmd[-1] == "candidate" and "up" in cmd:
            raise subprocess.CalledProcessError(1,cmd)
        return SimpleNamespace(stdout=None)

    monkeypatch.setattr(runner.subprocess, "run", fake_run)
    assert tool.main(["--backup",str(backup),"--apply","--rehearse"]) == 2
    inputs = [b for cmd,b in calls if b.startswith(b"SQLite format 3")]
    assert len(inputs) == 1
    assert calls[-2][0][-2:] == ["down","--volumes"]
    assert calls[-1][0][3:5] == ["image","rm"]


def test_reject_hard_link(backup):
    try:
        os.link(backup, backup.with_name("second.db"))
    except OSError:
        pytest.skip("Filesystem does not permit hard links")
    assert tool.main(["--backup",str(backup)]) == 2


def test_no_output_in_checkout_or_overwrite(backup, tmp_path):
    with pytest.raises(ValueError):
        tool.publish(b"test", tool.ROOT)
    first = tool.publish(b"first",tmp_path)
    second = tool.publish(b"second",tmp_path)
    assert first != second
    assert (tmp_path / first / "fixture.sqlite").read_bytes() == b"first"
