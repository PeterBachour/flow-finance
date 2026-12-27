from datetime import date
import unittest
from app.v7_long_range import MonthlyFlow, project_months

def m(y, n):
    return date(y,n,1)

class LongRangeTests(unittest.TestCase):
    def test_explicit_transition_employment_housing_purchase(self):
        flows = (
            MonthlyFlow("r","remplacement","replacement",200000,m(2027,1),m(2027,3)),
            MonthlyFlow("s","salaire","salary",300000,m(2027,4),m(2029,12)),
            MonthlyFlow("l","loyer","rent",-90000,m(2027,1),m(2027,6)),
            MonthlyFlow("c","crédit","mortgage",-80000,m(2027,11),m(2029,12)),
            MonthlyFlow("p","achat échelonné","purchase",-50000,m(2027,7),m(2027,10)),
            MonthlyFlow("e","épargne","saving",-10000,m(2027,1),m(2029,12)),
        )
        result = project_months(m(2027,1),36,100000,50000,flows)
        points = result["points"]
        self.assertEqual(len(points),36)
        self.assertEqual(points[-1]["month"],"2029-12-01")
        self.assertEqual(points[3]["income_cents"],300000)
        self.assertNotIn("rent",points[6]["by_kind_cents"])
        self.assertEqual(points[6]["by_kind_cents"]["purchase"],-50000)
        self.assertNotIn("purchase",points[10]["by_kind_cents"])
        self.assertEqual(points[10]["by_kind_cents"]["mortgage"],-80000)
        self.assertEqual(result["closing_cents"],100000+3*200000+33*300000-6*90000-26*80000-4*50000-36*10000)
        self.assertEqual(result["confidence"],"explicit_assumptions_only")
        self.assertEqual(result["first_below_reserve_month"],"2027-01-01")

    def test_monthly_envelope_detects_negative_even_if_end_positive(self):
        flows=(MonthlyFlow("s","salary","salary",20000,m(2027,1),m(2027,1)),
               MonthlyFlow("d","purchase","purchase",-15000,m(2027,1),m(2027,1)))
        r=project_months(m(2027,1),1,10000,0,flows)
        self.assertEqual(r["closing_cents"],15000)
        self.assertEqual(r["minimum_before_credits_cents"],-5000)
        self.assertEqual(r["first_overdraft_month"],"2027-01-01")

    def test_reject_bad_inputs_and_duplicate_ids(self):
        f=MonthlyFlow("id","rent","rent",-100,m(2027,1),m(2027,2))
        cases=[(m(2027,1),37,0,0,()),(m(2027,1),1,0,0,(f,)),
               (m(2027,1),2,0,0,(f,f)),(m(2027,1),2,0,-1,()),
               (m(2027,1),2,0,0,(MonthlyFlow("x","invalid","salary",-100,m(2027,1),m(2027,2)),))]
        for args in cases:
            with self.assertRaises(ValueError):
                project_months(*args)
