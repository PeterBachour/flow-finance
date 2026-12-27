"""Integration in a separate process: never change the suite's database."""
import subprocess
import sys
import textwrap

def test_local_operations():
    script = textwrap.dedent("""
        import sqlite3, tempfile, uuid
        from pathlib import Path
        from datetime import date,timedelta
        from app.v7_lab import make_copy,create_app
        from fastapi.testclient import TestClient
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            path=make_copy(None,root)
            app=create_app(path)
            from app import db
            from app.v7_operations import today
            host="http://127.0.0.1:8013"
            headers={"Origin":host}
            with TestClient(app,base_url=host) as client:
                day=today()
                with db.connection() as conn:
                    conn.execute("INSERT INTO accounts(id,name,current_balance_cents,balance_as_of,include_in_safe_to_spend) VALUES(1,'Synthetic',100000,?,1)",(day.isoformat(),))
                    conn.execute("INSERT OR IGNORE INTO categories(name) VALUES('Alimentation')")
                    conn.execute("INSERT INTO planned_transactions(account_id,due_date,amount_cents,label) VALUES(1,?,-10000,'Fictif')",((day+timedelta(days=2)).isoformat(),))
                assert client.get("/v7/").status_code==200
                assert client.get("/static/v7-lab.js").status_code==200
                assert client.get("/api/accounts").json()[0]["current_balance_cents"]==100000
                assert client.get("/api/update/status").status_code==403
                payload=dict(account_id=1,daily_cents=1000,covered_until=(day+timedelta(days=60)).isoformat(),reconciled=True,calendar_verified=True)
                assert client.post("/api/v7/projection",json=payload).status_code==403
                r=client.post("/api/v7/projection",headers=headers,json=payload)
                assert r.status_code==200,r.text
                assert r.json()["status"]=="available",r.text
                assert client.post("/api/v7/projection",headers=headers,json={**payload,"calendar_verified":False}).json()=={"status":"incomplete_calendar"}
                expense=dict(account_id=1,booking_date=day.isoformat(),amount_cents=500,label="Synthetic expense",category="Alimentation",request_id=str(uuid.uuid4()),posted_confirmed=True)
                assert client.post("/api/v7/expenses",headers=headers,json=expense).json()["status"]=="recorded"
                assert client.post("/api/v7/expenses",headers=headers,json=expense).json()["status"]=="already_recorded"
                assert client.post("/api/v7/expenses",headers=headers,json={**expense,"request_id":str(uuid.uuid4())}).status_code==409
                assert client.post("/api/v7/expenses",headers=headers,json={**expense,"amount_cents":501}).status_code==409
                assert client.post("/api/v7/expenses",headers=headers,json={**expense,"posted_confirmed":False}).status_code==400
                assert client.get("/api/accounts").json()[0]["current_balance_cents"]==100000
                observation=dict(account_id=1,balance_cents=99500,bank_date=day.isoformat(),bank_confirmed=True)
                assert client.post("/api/v7/balance",headers=headers,json={**observation,"bank_confirmed":False}).status_code==400
                assert client.post("/api/v7/balance",headers=headers,json=observation).status_code==200
                assert client.get("/api/accounts").json()[0]["current_balance_cents"]==99500
            assert sqlite3.connect(path).execute("PRAGMA integrity_check").fetchone()==("ok",)
        """)
    subprocess.run([sys.executable,"-c",script], check=True)

def test_copy_refuses_active_database():
    script = textwrap.dedent("""
        import sqlite3,tempfile
        from pathlib import Path
        from app.v7_lab import make_copy
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"flow.db"
            sqlite3.connect(p).close()
            before=p.read_bytes()
            try: make_copy(p,Path(tmp))
            except Exception as e: assert "backup_required" in str(e), repr(e)
            else: raise AssertionError("active database accepted")
            assert p.read_bytes()==before
        """)
    subprocess.run([sys.executable,"-c",script], check=True)

def test_closed_backup_copy_and_restore_isolation():
    script = textwrap.dedent("""
        import sqlite3,tempfile
        from pathlib import Path
        from app.v7_lab import make_copy
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            p=root/"flow-20270101-120000-000001.db"
            with sqlite3.connect(p) as c:
                c.execute("CREATE TABLE sample (n INTEGER)")
                c.execute("INSERT INTO sample VALUES(42)")
            before=p.read_bytes()
            trial=make_copy(p,root)
            with sqlite3.connect(trial) as c:
                assert c.execute("SELECT n FROM sample").fetchone()==(42,)
                c.execute("UPDATE sample SET n=99")
            assert p.read_bytes()==before
            restored=make_copy(p,root)
            with sqlite3.connect(restored) as c:
                assert c.execute("SELECT n FROM sample").fetchone()==(42,)
                assert c.execute("PRAGMA integrity_check").fetchone()==("ok",)
        """)
    subprocess.run([sys.executable,"-c",script], check=True)
