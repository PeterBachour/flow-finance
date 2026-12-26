"""Financial and HTTP contracts of the isolated January preview."""
import json
import re
import unittest

from fastapi.testclient import TestClient

from app.preview_v7 import Scenario, app, project, render_page


class PreviewTest(unittest.TestCase):
    def test_budget_and_pre_credit_low(self):
        view = project(Scenario())
        self.assertEqual((view["due"], view["remaining"], view["daily"], view["living"]),
                         (234000, 76000, 2451, 46500))
        self.assertEqual((view["extra"], view["without"], view["closing"]),
                         (29500, 59500, 379500))
        self.assertEqual((view["lowDay"], view["low"], view["before"][27]), (28, 64000, 64000))
        self.assertEqual(view["curve"][27], 384000)

    def test_confirmed_transfer_consumes_one_reservation(self):
        view = project(Scenario(paid=["joint"]))
        self.assertEqual((view["balance"], view["due"], view["extra"]), (220000, 114000, 29500))

    def test_living_spillover_and_unbudgeted_purchase(self):
        for living, extra, expected in ((1000, 0, 29500), (1501, 0, 29499), (0, 10000, 19500)):
            self.assertEqual(project(Scenario(living=living, extra=extra))["extra"], expected)

    def test_salary_moves_from_forecast_to_cash(self):
        view = project(Scenario(paid=["income"]))
        self.assertEqual((view["balance"], view["without"], view["closing"]), (660000, 379500, 379500))

    def test_overdraft_despite_positive_close(self):
        view = project(Scenario(opening=260000))
        self.assertEqual((view["below"], view["overdraft"], view["lowDay"]), (10, 21, 28))
        self.assertEqual((view["margin"], view["extra"], view["low"], view["closing"]),
                         (-50500, 0, -16000, 299500))

    def test_unreliable_inputs_have_no_fallback_amount(self):
        for quality, reason in (("gap", "incomplete_calendar"), ("stale", "stale_balance")):
            self.assertEqual(project(Scenario(quality=quality)), {"status": reason})

    def test_http_and_isolation(self):
        with TestClient(app) as client:
            response = client.get("/")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["cache-control"], "no-store")
            self.assertIn('"cases":null', response.text)
            self.assertNotIn("/*FLOW_", response.text)
            self.assertEqual(client.get("/api/health").status_code, 404)
            self.assertEqual(client.post("/scenario", json={"extra": 1}).json()["extra"], 29499)
            self.assertEqual(client.post("/scenario", json={}).json()["extra"], 29500)

    def test_reject_ambiguous_payments_and_invalid_cents(self):
        with TestClient(app) as client:
            for body in ({"paid": ["joint", "joint"]}, {"paid": ["unknown"]},
                         {"opening": True}, {"extra": 1.0}, {"extra": -1},
                         {"opening": 100000000}, {"living": "10"}, {"other": 1}):
                self.assertEqual(client.post("/scenario", json=body).status_code, 422)

    def test_offline_export_for_every_payment_combination(self):
        page = render_page(offline=True)
        data = json.loads(re.search(r'<script id="data" type="application/json">(.*?)</script>', page)[1])
        self.assertNotIn("/*FLOW_", page)
        cases = data["cases"]
        self.assertEqual(len(cases), 2050)
        self.assertEqual(data["initial"], cases["340000/0/0/0"])
        self.assertEqual(cases["stale"], {"status": "stale_balance"})
        self.assertEqual(cases["gap"], {"status": "incomplete_calendar"})
        # Reconstruct the ledger day by day independently of cashflow_v7.
        ledger = [(2, -120000), (2, -15000), (3, -30000), (3, -30000),
                  (10, -24000), (15, -11000), (22, -4000), (28, 320000)]
        for opening in (340000, 260000):
            for living in (0, 1000):
                for extra in (0, 10000):
                    for mask in range(256):
                        key = f"{opening}/{living}/{extra}/{mask}"
                        view = cases[key]
                        balance = opening - living - extra
                        pending = [0] * 32
                        for i, (day, amount) in enumerate(ledger):
                            if mask & (1 << i):
                                balance += amount
                            else:
                                pending[day] += amount
                        self.assertEqual(view["balance"], balance, key)
                        without = opening - 234000 - 46500 - extra + (320000 if mask & 128 else 0)
                        self.assertEqual(view["without"], without, key)
                        self.assertEqual(view["extra"], max(0, without - 30000), key)
                        before, close = [], []
                        for day in range(1, 32):
                            balance -= 1500 - (living if day == 1 else 0)
                            before.append(balance + min(0, pending[day]))
                            balance += pending[day]
                            close.append(balance)
                        self.assertEqual((view["before"], view["curve"]), (before, close), key)
                        self.assertEqual((view["low"], view["closing"]), (min(before), close[-1]), key)


if __name__ == "__main__":
    unittest.main()
