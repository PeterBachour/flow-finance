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
                assert client.get("/v7/manifest.webmanifest").json()["scope"]=="/v7/"
                assert client.get("/v7/sw.js").status_code==200
                assert client.get("/sw.js").status_code==403
                assert client.get("/api/accounts").headers["cache-control"]=="no-store"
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
                editable=client.get("/api/v7/expenses?account_id=1").json()[0]
                current=client.get("/api/v7/expenses/"+str(editable["id"])).json()
                corrected=dict(amount_cents=501,label="Corrected",category="Alimentation",booking_date=day.isoformat(),revision=current["revision"],confirmed=True)
                url="/api/v7/expenses/"+str(editable["id"])
                assert client.patch(url,headers=headers,json={**corrected,"confirmed":False}).status_code==400
                assert client.patch(url,headers=headers,json=corrected).json()["status"]=="corrected"
                assert client.patch(url,headers=headers,json=corrected).status_code==409
                assert client.get("/api/accounts").json()[0]["current_balance_cents"]==100000
                observation=dict(account_id=1,balance_cents=99500,bank_date=day.isoformat(),bank_confirmed=True)
                assert client.post("/api/v7/balance",headers=headers,json={**observation,"bank_confirmed":False}).status_code==400
                assert client.post("/api/v7/balance",headers=headers,json=observation).status_code==200
                assert client.get("/api/accounts").json()[0]["current_balance_cents"]==99500
                plan=dict(account_id=1,due_date=(day+timedelta(days=4)).isoformat(),amount_cents=-2000,label="Savings",kind="saving",request_id=str(uuid.uuid4()),confirmed=True)
                assert client.post("/api/v7/plans",headers=headers,json=plan).json()["status"]=="recorded"
                assert client.post("/api/v7/plans",headers=headers,json=plan).json()["status"]=="already_recorded"
                assert client.post("/api/v7/plans",headers=headers,json={**plan,"request_id":str(uuid.uuid4())}).status_code==409
                assert client.post("/api/v7/plans",headers=headers,json={**plan,"amount_cents":2000}).status_code==400
                assert client.get("/api/accounts").json()[0]["current_balance_cents"]==99500
                assert client.post("/api/v7/projection",headers=headers,json=payload).json()["v7"]["outflows_by_kind_cents"]["saving"]==2000
                csv=b"Date;Libelle;Montant\\n01/12/2026;ZXY_TEST_A;-12,34\\n02/12/2026;ZXY_TEST_B;-15,23\\n"
                staged=client.post("/api/imports/bulk/analyze",headers=headers,data={"account_id":"1"},files=[("files",("synthetic.csv",csv,"text/csv"))])
                assert staged.status_code==201,staged.text
                st=staged.json()
                assert st["documents"][0]["status"]=="ready",st
                assert client.get("/api/imports/inbox").json()==[]
                commit=client.post(f"/api/imports/bulk/{st['batch_id']}/commit",headers=headers,json={})
                assert commit.status_code==200,commit.text
                rows=client.get("/api/imports/inbox").json()
                assert len(rows)==2,rows
                review=dict(ids=[row["id"] for row in rows],category="Alimentation",transaction_type="expense")
                preview=client.post("/api/v7/review-selection",headers=headers,json=review).json()
                assert preview["status"]=="preview",preview
                assert len(client.get("/api/imports/inbox").json())==2
                assert client.post("/api/v7/review-selection",headers=headers,json={**review,"fingerprint":"bad"}).status_code==409
                assert client.post("/api/v7/review-selection",headers=headers,json={**review,"fingerprint":preview["fingerprint"]}).json()=={"status":"reviewed","count":2}
                assert client.get("/api/imports/inbox").json()==[]
                assert client.post("/api/v7/review-selection",headers=headers,json={**review,"fingerprint":preview["fingerprint"]}).status_code==409
                scenario=dict(start="2027-01-01",months=36,opening_cents=100000,reserve_cents=20000,flows=[dict(id="f",label="Fixture",kind="rent",amount_cents=-20000,start="2027-01-01",end="2027-03-01")])
                with db.connection() as conn: count=conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
                result=client.post("/api/v7/scenarios/monthly",headers=headers,json=scenario)
                assert result.status_code==200,result.text
                assert len(result.json()["points"])==36
                assert result.json()["closing_cents"]==40000
                with db.connection() as conn: assert conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]==count
            from contextlib import closing
            with closing(sqlite3.connect(path)) as check:
                assert check.execute("PRAGMA integrity_check").fetchone()==("ok",)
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
            from contextlib import closing
            with closing(sqlite3.connect(p)) as c, c:
                c.execute("CREATE TABLE sample (n INTEGER)")
                c.execute("INSERT INTO sample VALUES(42)")
            before=p.read_bytes()
            trial=make_copy(p,root)
            with closing(sqlite3.connect(trial)) as c, c:
                assert c.execute("SELECT n FROM sample").fetchone()==(42,)
                c.execute("UPDATE sample SET n=99")
            assert p.read_bytes()==before
            restored=make_copy(p,root)
            with closing(sqlite3.connect(restored)) as c, c:
                assert c.execute("SELECT n FROM sample").fetchone()==(42,)
                assert c.execute("PRAGMA integrity_check").fetchone()==("ok",)
        """)
    subprocess.run([sys.executable,"-c",script], check=True)
