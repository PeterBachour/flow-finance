import pytest
from app import db
from app.imports import record_statement_balance, refresh_review_counts
from app.startup import initialize


@pytest.fixture
def database(tmp_path, monkeypatch):
    monkeypatch.setattr(db, 'DB_PATH', tmp_path / 'fixture.sqlite')
    db.init_db()
    with db.connection() as conn:
        conn.execute("INSERT INTO accounts(name,current_balance_cents) VALUES('Synthetic',777)")
        conn.execute("UPDATE categories SET group_name='custom' WHERE name='Salaire'")
    initialize()
    return db


def test_upgrade_twice(database):
    def state():
        with database.connection() as conn:
            assert not conn.execute('PRAGMA foreign_key_check').fetchall()
            assert conn.execute("SELECT group_name FROM categories WHERE name='Salaire'").fetchone()[0] == 'custom'
            assert conn.execute('SELECT current_balance_cents FROM accounts').fetchone()[0] == 777
            assert 'statement_balance_date' in {r[1] for r in conn.execute('pragma table_info(imports)')}
            return dict(conn.execute('SELECT name,seq FROM sqlite_sequence'))
    before = state()
    initialize()
    assert state() == before


@pytest.mark.parametrize('manual,quality,end,closing,expected', [
    (None,'ok','2025-01-31',900,900),
    ('2025-01-01','review','2025-01-31',900,900),
    ('2025-01-31','ok','2025-01-31',900,777),
    ('2025-02-01','ok','2025-01-31',900,777),
    (None,'warning','2025-01-31',900,777),
    (None,'ok','2025-01-31',901,777),
    (None,'ok','2099-01-31',900,777),
    (None,'ok',None,900,777),
])
def test_bank_balance(database, manual, quality, end, closing, expected):
    with database.connection() as conn:
        conn.execute('UPDATE accounts SET balance_as_of=?', (manual,))
        key = conn.execute("""INSERT INTO imports(account_id,filename,source_type,status,
            period_start,period_end,opening_balance_cents,debit_total_cents,
            closing_balance_cents,quality_status,review_rows,total_rows,imported_rows)
            VALUES(1,'fixture','pdf','completed','2025-01-01',?,1000,100,?,?,?,1,1)""",
            (end or '2025-01-31',closing,quality,int(quality=='review'))).lastrowid
        record_statement_balance(conn,key,{'statement_balance_date':end})
        if quality == 'review':
            assert conn.execute('SELECT current_balance_cents FROM accounts').fetchone()[0] == 777
            refresh_review_counts(conn,{key})
        assert tuple(conn.execute('SELECT current_balance_cents,balance_as_of FROM accounts').fetchone()) == (
            expected, end if expected == 900 else manual)
