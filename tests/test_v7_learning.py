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


class Learning(unittest.TestCase):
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
        self.url = "/api/v7/review-selection"
        self.add(1, -5000)

    def add(self, account, amount, day=1, label="CAFE TEST", kind="expense"):
        with db.connection() as conn:
            key = conn.execute("""INSERT INTO transactions(account_id,amount_cents,booking_date,label,transaction_type)
                VALUES(?,?,?,?,?)""",(account,amount,f"2027-01-{day:02}",label,kind)).lastrowid
            conn.execute("""INSERT INTO transaction_import_meta(transaction_id,import_id,fingerprint,normalized_label)
                         VALUES(?,?,?,'TEST')""",(key,account,str(key)))

    def hints(self):
        r = self.client.post("/api/v7/review-suggestions",json={"ids":list(range(1,10))})
        self.assertEqual(r.status_code,200)
        return r.json()

    def classify(self, ids, category="Restaurants"):
        data = dict(ids=ids, category=category, transaction_type="expense")
        preview = self.client.post(self.url,json=data)
        self.assertEqual(preview.status_code,200,preview.text)
        data["fingerprint"] = preview.json()["fingerprint"]
        self.assertEqual(self.client.post(self.url,json=data).status_code,200)

    def test_explicit_only(self):
        self.add(1,-200,2)
        self.add(1,-300,3," cafe   test ")
        self.assertEqual(self.hints(),[])
        self.classify([1])
        self.assertEqual(self.hints(),[])
        self.classify([2])
        expected = [dict(id=3,category="Restaurants",days=2)]
        self.assertEqual(self.hints(),expected)
        self.assertEqual(self.hints(),expected)
        self.add(1,-400,4)
        self.classify([3],"Shopping")
        self.assertEqual(self.hints(),[])

    def test_scope(self):
        self.add(1,-200,2)
        self.classify([1,2])
        self.add(2,-300,3)
        self.add(1,300,3)
        self.add(1,-300,3,"CAFE TEST 2")
        self.add(1,-300,3,kind="transfer")
        self.assertEqual(self.hints(),[])
        self.add(1,-300,4)
        with db.connection() as conn:
            conn.execute("UPDATE categories SET is_active=0 WHERE name='Restaurants'")
        self.assertEqual(self.hints(),[])

    def test_same_day_and_auto(self):
        self.add(1,-200)
        self.add(1,-300,3)
        self.add(1,-300,4)
        self.classify([1,2])
        with db.connection() as conn:
            conn.execute("UPDATE transactions SET category='Restaurants' WHERE id=3")
            conn.execute("UPDATE transaction_import_meta SET review_status='accepted' WHERE transaction_id=3")
        self.assertEqual(self.hints(),[])

    def test_transfer_hint(self):
        for day in (1,2,3):
            self.add(1,-100,day,"VIR TEST")
        self.classify([2,3])
        self.assertEqual(self.hints(),[])
