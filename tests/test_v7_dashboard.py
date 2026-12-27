import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from datetime import date
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app import db
from app.v2_migrations import ensure_v2_schema
from app.imports import ensure_import_schema
from app.transfer_intelligence import ensure_transfer_schema
from app.v7_operations import router

class Dashboard(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup)
        override=patch.object(db,"DB_PATH",Path(folder.name)/"sandbox.sqlite");override.start();self.addCleanup(override.stop)
        db.init_db()
        with db.connection() as c:
            ensure_v2_schema(c);ensure_import_schema(c);ensure_transfer_schema(c)
            c.execute("INSERT INTO accounts(id,name,current_balance_cents) VALUES(1,'Courant',100000)")
            c.execute("INSERT INTO accounts(id,name,current_balance_cents) VALUES(2,'Autre',50000)")
            c.execute("INSERT INTO planned_transactions(account_id,due_date,amount_cents,label,kind,certainty,status,source_type,source_status,source_key) VALUES(1,'2027-01-03',-20000,'Loyer','commitment','confirmed','planned','manual','confirmed','test')")
            c.execute("INSERT INTO recurring_transactions(account_id,label,amount_cents,day_of_month) VALUES(1,'Internet',-3000,10)")
        self.client=TestClient(FastAPI())
        self.client.app.include_router(router)
        self.clock=patch("app.v7_operations.today",return_value=date(2027,1,1));self.clock.start();self.addCleanup(self.clock.stop)

    def test_dashboard_explains_known_outflows(self):
        r=self.client.get('/api/v7/dashboard?account_id=1');self.assertEqual(r.status_code,200)
        data=r.json();self.assertEqual(data['balance_cents'],100000);self.assertEqual(data['available_before_living_cents'],77000)
        self.assertEqual(data['planned'][0]['label'],'Loyer')

    def test_calendar_sorted_and_isolated(self):
        r=self.client.get('/api/v7/calendar?account_id=1&days=60');self.assertEqual(r.status_code,200)
        events=r.json()['events'];self.assertEqual([e['label'] for e in events],['Loyer','Internet','Internet'])
        self.assertEqual(self.client.get('/api/v7/calendar?account_id=2').json()['events'],[])

    def test_bad_horizon_and_account(self):
        self.assertEqual(self.client.get('/api/v7/calendar?account_id=1&days=0').status_code,400)
        self.assertEqual(self.client.get('/api/v7/calendar?account_id=9').status_code,404)

if __name__=='__main__': unittest.main()
