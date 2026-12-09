import unittest

from ai.assistant_engine import build_context, load_kpi_summary, local_answer


class AssistantEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.summary = load_kpi_summary()

    def test_summary_contains_expected_sections(self):
        self.assertIn("overall", self.summary)
        self.assertEqual(len(self.summary["by_category"]), 5)
        self.assertEqual(len(self.summary["by_region"]), 4)

    def test_context_is_serialisable_and_grounded(self):
        context = build_context(self.summary)
        self.assertIn("delayed_orders_pct", context)
        self.assertIn("top_suppliers_by_revenue", context)

    def test_local_delay_answer_mentions_calculated_signal(self):
        answer = local_answer("Where are delays highest?", self.summary)
        self.assertIn("Delay analysis", answer)
        self.assertIn("delayed orders", answer)

    def test_local_supplier_answer_mentions_supplier_id(self):
        answer = local_answer("Which suppliers need attention?", self.summary)
        self.assertIn("SUP", answer)
        self.assertIn("fill rate", answer)


if __name__ == "__main__":
    unittest.main()
