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


def test_app_boundary(database, monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    import re
    origin = 'https://testserver'
    monkeypatch.setenv('FLOW_ORIGIN', origin)
    monkeypatch.delenv('FLOW_PASSWORD', raising=False)
    with TestClient(app, base_url=origin) as client:
        assert client.get('/api/health').status_code == 200
        assert client.get('/api/accounts').status_code == 503
        monkeypatch.setenv('FLOW_PASSWORD', 'synthetic-only-password')
        for path in ('/', '/api/accounts', '/api/v7/dashboard', '/openapi.json'):
            assert client.get(path).status_code == 401
        client.auth = ('flow', 'synthetic-only-password')
        assert client.get('/', headers={'Host':'bad'}).status_code == 403
        assert client.get('/api/accounts').headers['cache-control'] == 'no-store'
        assert 'href="/legacy/"' in client.get('/').text
        assert 'v4-ui.js' in client.get('/legacy/').text
        assert client.get('/static/v7-lab.html').status_code == 404
        worker = client.get('/sw.js').text
        for url in re.findall("'(/[^']+)'", worker.split('];')[0]):
            assert client.get(url).status_code == 200, url
        path = '/api/v7/projection'
        for headers in ({}, {'Origin':'null'}, {'Origin':origin+'.bad'}, {'Origin':'http://testserver'}):
            assert client.post(path, headers=headers).status_code == 403
        client.headers.update({'Origin':origin})
        assert client.post('/api/update/check').status_code == 403
        payload = dict(account_id=1,daily_cents=0,covered_until='2099-01-01',
                       calendar_verified=True,reconciled=False)
        assert client.post(path,json=payload).json()['status'] == 'unreconciled'
        payload.update(reconciled=True,calendar_verified=False)
        assert client.post(path,json=payload).json()['status'] == 'incomplete_calendar'
        payload.update(calendar_verified=True)
        assert client.post(path,json=payload).json()['status'] == 'account_scope'
        scope = '/api/v7/projection-account'
        assert client.post(scope,json=dict(account_id=1,confirmed=False)).status_code == 400
        assert client.post(scope,json=dict(account_id=1,confirmed=True)).status_code == 200
        assert client.post(scope,json=dict(account_id=1,confirmed=True)).status_code == 409
        assert client.post(path,json=payload).json()['status'] == 'missing_balance_date'
        with database.connection() as conn:
            conn.execute("UPDATE accounts SET balance_as_of='2020-01-01'")
        assert client.post(path,json=payload).json()['status'] == 'stale_balance'


def test_upload_and_replay(database, monkeypatch):
    from app.main import app
    from fastapi.testclient import TestClient
    from app import imports, import_routes

    origin = 'http://127.0.0.1:8010'
    monkeypatch.setenv('FLOW_ORIGIN', origin)
    monkeypatch.setenv('FLOW_PASSWORD', 'synthetic-only-password')
    rows = [dict(booking_date='2025-01-15', amount_cents=100, label='REMBOURSEMENT TEST')]
    metadata = dict(period_start='2025-01-01', period_end='2025-01-31',
                    opening_balance_cents=500, closing_balance_cents=600)
    monkeypatch.setattr(import_routes, 'parse_statement', lambda *_: ('pdf','LCL',rows))
    monkeypatch.setattr(imports, 'parse_lcl_pdf_layout', lambda _: (rows,metadata))
    with TestClient(app,base_url=origin,headers={'Origin':origin}) as client:
        client.auth = ('flow','synthetic-only-password')
        for duplicate in (False, True):
            response = client.post('/api/imports', data={'account_id':1},
                                   files={'file':('fixture.pdf',b'synthetic')})
            assert response.status_code == 201, response.text
            assert response.json()['duplicate_statement'] is duplicate
            account = client.get('/api/accounts').json()[0]
            assert (account['current_balance_cents'],account['balance_as_of']) == (600,'2025-01-31')
        with database.connection() as conn:
            assert conn.execute('SELECT COUNT(*) FROM transactions').fetchone()[0] == 1
