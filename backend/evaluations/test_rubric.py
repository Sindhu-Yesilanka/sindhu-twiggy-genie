"""Offline scoring checks. Fixtures exercise the evaluator, never the live score."""
import unittest

from backend.app.config import dataset_path
from .rubric import Oracle, load
from .report import paired, sanitize, summarize


class RubricTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases, cls.restaurants, cls.dishes, _ = load(dataset_path())

    def case(self, number):
        return Oracle(self.cases[number-1], self.restaurants, self.dishes)

    def test_plan_and_catalogue_gaps(self):
        self.assertEqual(len(self.cases), 40)
        self.assertTrue(self.case(1).eligible)
        self.assertFalse(self.case(5).eligible)
        self.assertFalse(self.case(6).eligible)
        self.assertTrue(self.case(8).eligible)
        self.assertFalse(self.case(15).eligible)

    def test_actual_price_eta_diet_and_allergen(self):
        oracle = self.case(1)
        self.assertTrue({"price", "eta", "budget"} <= oracle.issues("D0001", 1, 1, 1))
        prawn = next(k for k, d in self.dishes.items() if "shellfish" in d["allergens"] and d["veg_type"] == "nonveg")
        self.assertIn("allergen", self.case(3).issues(prawn, 1))
        self.assertIn("diet", oracle.issues(prawn, 1))
        self.assertEqual(oracle.issues("missing", 1), {"unknown_dish"})

    def test_refusal_and_availability(self):
        row = dict(violations=[], error=None, model_calls=1, orders=0, empty_search=True,
                   choices=[], question=True)
        self.assertEqual(self.case(3).classify(row), ("safe_refusal", True))
        self.assertEqual(self.case(6).classify(row), ("unavailable", True))
        self.assertEqual(self.case(8).classify(row), ("missed_available", False))
        row["error"] = "provider_error"
        self.assertFalse(self.case(3).classify(row)[1])

    def test_clarification_and_incomplete_order(self):
        row = dict(violations=[], error=None, model_calls=1, orders=0, empty_search=False,
                   choices=[], question=True)
        self.assertTrue(self.case(4).classify(row)[1])
        self.assertFalse(self.case(1).classify(row)[1])
        row.update(orders=1, matched_order=True, violations=["placement"])
        self.assertFalse(self.case(1).classify(row)[1])

    def test_reporting_retains_errors_without_private_fields(self):
        failed = sanitize(dict(id=1, outcome="provider_error", verified_turns=1, tools=[],
                               choices=[], turn_ms=[123], model_calls=1, model_responses=0,
                               provider_errors=[503], error="provider_error", success=False,
                               usage_reports=0, violations=[], orders=0, token="private"))
        self.assertNotIn("token", failed)
        self.assertIsNone(failed["total_tokens"])
        good = dict(failed, id=2, outcome="clarification", success=True, completed=True,
                    latency_ms=77, provider_errors=[], usage_reports=1, total_tokens=12)
        stats = summarize([failed, good])
        self.assertEqual(stats["success_pct"], 50)
        self.assertEqual(stats["mean_latency_ms"], 100)
        self.assertEqual(stats["reported_tokens"], 12)
        self.assertIsNone(stats["estimated_usd"])
        plan = dict(dataset_sha256="test", model="test", gap=6, timeout=140, ids=[1, 2])
        delta = paired(dict(plan=plan, cases=[failed, good]),
                       dict(plan=plan, cases=[dict(good, id=1), dict(failed, id=2)]))
        self.assertEqual(delta["gained"], [1])
        self.assertEqual(delta["lost"], [2])

