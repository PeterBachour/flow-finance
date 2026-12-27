import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from app import db
from app.v2_migrations import ensure_v2_schema
from app.imports import ensure_import_schema
from app.transfer_intelligence import ensure_transfer_schema
from app.v7_operations import router


class Debits(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        override = patch.object(db, "DB_PATH", Path(folder.name)/"sandbox.sqlite")
        override.start()
        self.addCleanup(override.stop)
        db.init_db()
        with db.connection() as conn:
            ensure_v2_schema(conn)
            ensure_import_schema(conn)
            ensure_transfer_schema(conn)
            for i in [1, 2, 3]:
                conn.execute("INSERT INTO accounts(id,name,current_balance_cents) VALUES(?,?,12345)", (i,str(i)))
                conn.execute("INSERT INTO imports(id,account_id,filename,source_type) VALUES(?,?,'test','csv')",(i,i))
        app = FastAPI()
        app.include_router(router)
        self.client = TestClient(app)
        from datetime import date
        clock = patch("app.v7_operations.today",return_value=date(2028,3,4))
        clock.start()
        self.addCleanup(clock.stop)
        self.sql("""UPDATE imports SET status='completed',period_start='2027-12-01',
            period_end='2028-03-03',quality_status='verified',opening_balance_cents=0,
            closing_balance_cents=0 WHERE id=1""")
        self.rule()

    def sql(self, sql):
        with db.connection() as conn:
            conn.execute(sql)

    def rule(self):
        self.sql("""INSERT INTO recurring_transactions(account_id,label,amount_cents,day_of_month,tolerance_cents)
            VALUES(1,'PRLV TEST',-5000,31,10)""")

    def add(self, day, value=5000, label="prlv  Test"):
        with db.connection() as conn:
            i = conn.execute("""INSERT INTO transactions(account_id,label,booking_date,amount_cents,transaction_type)
                VALUES(1,?,?,?,'expense')""",(label,day,-value)).lastrowid
            conn.execute("""INSERT INTO transaction_import_meta(transaction_id,import_id,fingerprint,normalized_label)
                VALUES(?,1,?,'TEST')""",(i,str(i)))
            conn.execute("UPDATE imports SET debit_total_cents=debit_total_cents+?,closing_balance_cents=closing_balance_cents-? WHERE id=1",(value,value))

    def alerts(self):
        r = self.client.get("/api/v7/debit-review?account_id=1")
        self.assertEqual(r.status_code,200)
        return r.json()["alerts"]

    def test_leap_and_change(self):
        self.add("2028-03-03",5011)
        a, = self.alerts()
        self.assertEqual((a["status"],a["due"],a["actual"]),("changed","2028-02-29",5011))
        self.assertEqual(self.alerts(),[a])

    def test_tolerance_and_duplicates(self):
        self.add("2028-02-29",4990)
        self.assertEqual(self.alerts(),[])
        self.add("2028-03-01")
        self.assertEqual(self.alerts()[0]["status"],"ambiguous")

    def test_absence(self):
        self.assertEqual(self.alerts()[0]["status"],"possibly_stopped")
        self.add("2028-01-31")
        self.assertEqual(self.alerts()[0]["status"],"missing")

    def test_gap(self):
        self.sql("UPDATE imports SET period_end='2028-03-02' WHERE id=1")
        self.assertEqual(self.alerts()[0]["status"],"incomplete")
        self.sql("UPDATE imports SET period_end='2028-03-03',closing_balance_cents=1 WHERE id=1")
        self.assertEqual(self.alerts()[0]["status"],"incomplete")

    def test_unknown(self):
        self.sql("DELETE FROM recurring_transactions")
        for day in ("2027-12-30","2028-01-31","2028-02-29"):
            self.add(day)
        self.assertEqual(self.alerts()[0]["status"],"unplanned")
        self.add("2028-02-28")
        self.assertEqual(self.alerts(),[])

    def test_rules(self):
        self.rule()
        self.assertEqual(self.alerts()[0]["status"],"ambiguous")
        self.sql("UPDATE recurring_transactions SET is_active=0")
        self.assertEqual(self.alerts(),[])
        self.assertEqual(self.client.get("/api/v7/debit-review?account_id=4").status_code,404)

    def test_conflicting_evidence(self):
        self.add("2028-02-28")
        self.sql("UPDATE transactions SET is_internal_transfer=1")
        self.assertEqual(self.alerts()[0]["status"],"ambiguous")
        self.sql("""UPDATE imports SET account_id=1,status='completed',quality_status='warning',
            period_start='2028-02-28',period_end='2028-02-29' WHERE id=2""")
        self.assertEqual(self.alerts()[0]["status"],"incomplete")
