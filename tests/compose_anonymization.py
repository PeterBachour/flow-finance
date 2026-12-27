"""Exercise the local private rehearsal on the sealed synthetic CI backup only."""
import os
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path

from maintenance.anonymize_v6 import anonymize, main
from maintenance.rehearse_v6 import rehearse

CANARIES = (b"Synthetic current", b"Synthetic debit", b"2025-01-31", b"synthetic.csv",
            b"CI_PRIVATE_HASH", b"CI_PRIVATE_LABEL", b"CI_PRIVATE_PAYLOAD", b"CI_PRIVATE_VALUE")


def verify_and_rehearse(source):
    assert source.startswith(b"SQLite format 3") and all(token in source for token in CANARIES)
    with tempfile.TemporaryDirectory(prefix="flow-ci-profile-") as directory:
        path = Path(directory) / "flow-20250131-120000-000001.db"
        path.write_bytes(source)
        path.chmod(0o400)
        before = path.stat().st_mtime_ns
        assert main(["--backup", str(path)]) == 0
        assert list(path.parent.iterdir()) == [path]
        data, counts = anonymize(path)
        assert not any(token in data for token in CANARIES)
        assert counts["accounts"] == 2 and counts["transactions"] == 2
        with closing(sqlite3.connect(":memory:")) as conn:
            conn.deserialize(data)
            assert conn.execute("PRAGMA integrity_check").fetchone() == ("ok",)
            assert not conn.execute("PRAGMA foreign_key_check").fetchall()
            assert conn.execute("SELECT id,current_balance_cents FROM accounts ORDER BY id").fetchall() == [
                (1, 10001), (2, 10002)]
            assert conn.execute("SELECT account_id,amount_cents FROM transactions ORDER BY id").fetchall() == [
                (1, -500), (2, 500)]
            assert conn.execute("SELECT transaction_id,import_id,raw_payload FROM transaction_import_meta").fetchall() == [
                (1, 1, None)]
            assert "statement_balance_date" not in {r[1] for r in conn.execute("PRAGMA table_info(imports)")}
        print("Anonymization OK: canaries removed, synthetic amounts and relationships verified")
        rehearse(data)
        assert path.stat().st_mtime_ns == before and path.read_bytes() == source
        print("Private Compose rollback OK: original synthetic backup unchanged")


if __name__ == "__main__":
    if not __debug__ or os.getenv("GITHUB_ACTIONS") != "true" or sys.argv[1:] != ["--apply"]:
        raise SystemExit("Requires GitHub Actions, Python assertions and --apply")
    verify_and_rehearse(sys.stdin.buffer.read())
