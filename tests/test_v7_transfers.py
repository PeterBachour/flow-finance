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
from app.v7_transfers import router


class Transfers(unittest.TestCase):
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
        self.url = "/api/v7/transfer-pairs"
        self.add(1, -5000)

    def add(self, account, amount, day=1, label="VIR TEST", kind="expense"):
        with db.connection() as conn:
            key = conn.execute("""INSERT INTO transactions(account_id,amount_cents,booking_date,label,transaction_type)
                VALUES(?,?,?,?,?)""",(account,amount,f"2027-01-{day:02}",label,kind)).lastrowid
            conn.execute("""INSERT INTO transaction_import_meta(transaction_id,import_id,fingerprint,normalized_label)
                         VALUES(?,?,?,'TEST')""",(key,account,str(key)))

    def pairs(self):
        return self.client.get(self.url).json()["pairs"]

    def commit(self, pair, confirmed=True):
        return self.client.post(self.url,json=dict(revision=pair["revision"],confirmed=confirmed)).status_code

    def test_confirm_once(self):
        self.add(2,5000,4)
        pair, = self.pairs()
        self.assertEqual(self.commit(pair,False),400)
        self.assertEqual(self.commit(pair),200)
        self.assertEqual(self.commit(pair),409)
        with db.connection() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM internal_transfer_matches").fetchone()[0],1)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM accounts WHERE current_balance_cents=12345").fetchone()[0],3)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM transaction_import_meta WHERE review_status='accepted'").fetchone()[0],2)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM transactions WHERE is_internal_transfer=1").fetchone()[0],2)

    def test_ambiguous_credit(self):
        self.add(2,5000)
        pair, = self.pairs()
        self.add(3,5000)
        self.assertEqual(self.pairs(),[])
        self.assertEqual(self.commit(pair),409)

    def test_ambiguous_debit(self):
        self.add(2,5000)
        self.add(3,-5000)
        self.assertEqual(self.pairs(),[])

    def test_exclusions(self):
        self.add(1,5000)
        self.add(2,5001)
        self.add(2,5000,5)
        self.add(2,5000,kind="refund")
        self.add(2,5000,label="CARTE")
        self.assertEqual(self.pairs(),[])

    def test_rollback(self):
        self.add(2,5000)
        pair, = self.pairs()
        with patch("app.v7_transfers.refresh_review_counts",side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.commit(pair)
        self.assertEqual(self.pairs(),[pair])
