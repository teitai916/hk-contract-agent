import unittest
from decimal import Decimal

from contract_core import ApprovalStatus, HistoricalAmount, summarize_amounts


class AmountTests(unittest.TestCase):
    def test_threshold_is_strictly_greater_than_50000(self):
        history = [HistoricalAmount("H123B0001", Decimal("20000"), ApprovalStatus.APPROVED, Decimal("20000"), Decimal("0"))]
        exact = summarize_amounts("H123B0001", Decimal("30000"), history, current_internal_amount=Decimal("30000"), current_external_amount=Decimal("0"))
        above = summarize_amounts("H123B0001", Decimal("30000.01"), history, current_internal_amount=Decimal("30000.01"), current_external_amount=Decimal("0"))
        self.assertEqual(exact.cumulative_amount, Decimal("50000"))
        self.assertFalse(exact.exceeds_threshold)
        self.assertTrue(above.exceeds_threshold)

    def test_only_approved_history_for_same_contract_counts(self):
        history = [
            HistoricalAmount("H123B0001", Decimal("100"), ApprovalStatus.APPROVED, Decimal("100"), Decimal("0")),
            HistoricalAmount("H123B0001", Decimal("200"), ApprovalStatus.PENDING, Decimal("200"), Decimal("0")),
            HistoricalAmount("H123B0001", Decimal("300"), ApprovalStatus.RETURNED, Decimal("300"), Decimal("0")),
            HistoricalAmount("H123B0001", Decimal("400"), ApprovalStatus.CANCELLED, Decimal("400"), Decimal("0")),
            HistoricalAmount("H123B0001", Decimal("500"), ApprovalStatus.DRAFT, Decimal("500"), Decimal("0")),
            HistoricalAmount("H123A0001", Decimal("600"), ApprovalStatus.APPROVED, Decimal("600"), Decimal("0")),
        ]
        result = summarize_amounts("H123B0001", Decimal("10"), history, current_internal_amount=Decimal("10"), current_external_amount=Decimal("0"))
        self.assertEqual(result.approved_historical_amount, Decimal("100"))
        self.assertEqual(result.cumulative_amount, Decimal("110"))

    def test_signed_variation_and_internal_external_cumulative_totals(self):
        prior = HistoricalAmount(
            "H123B0001", Decimal("80000"), ApprovalStatus.APPROVED,
            internal_amount=Decimal("30000"), external_amount=Decimal("50000"),
        )
        result = summarize_amounts(
            "H123B0001", Decimal("-30000"), [prior],
            current_internal_amount=Decimal("-10000"), current_external_amount=Decimal("-20000"),
        )
        self.assertEqual(result.cumulative_amount, Decimal("50000"))
        self.assertFalse(result.exceeds_threshold)
        self.assertEqual(result.cumulative_internal_amount, Decimal("20000"))
        self.assertEqual(result.cumulative_external_amount, Decimal("30000"))

    def test_rejects_non_decimal_inputs_with_value_error(self):
        for bad_amount in (1.0, 1, "1", True):
            with self.subTest(value=bad_amount), self.assertRaisesRegex(ValueError, "Decimal"):
                summarize_amounts("H123B0001", bad_amount, [], current_internal_amount=Decimal("0"), current_external_amount=Decimal("0"))
        with self.assertRaisesRegex(ValueError, "Decimal"):
            summarize_amounts("H123B0001", Decimal("1"), [HistoricalAmount("H123B0001", 1.0, ApprovalStatus.APPROVED, Decimal("1"), Decimal("0"))], current_internal_amount=Decimal("1"), current_external_amount=Decimal("0"))

    def test_rejects_mismatched_historical_and_current_splits(self):
        history = [HistoricalAmount("H123B0001", Decimal("80000"), ApprovalStatus.APPROVED, Decimal("1"), Decimal("2"))]
        with self.assertRaisesRegex(ValueError, "(?i)historical.*equal"):
            summarize_amounts("H123B0001", Decimal("0"), history, current_internal_amount=Decimal("0"), current_external_amount=Decimal("0"))
        with self.assertRaisesRegex(ValueError, "Current.*equal"):
            summarize_amounts("H123B0001", Decimal("80000"), [], current_internal_amount=Decimal("1"), current_external_amount=Decimal("2"))

    def test_rejects_missing_split_data(self):
        with self.assertRaisesRegex(ValueError, "required"):
            summarize_amounts("H123B0001", Decimal("10"), [])
        history = [HistoricalAmount("H123B0001", Decimal("10"), ApprovalStatus.APPROVED)]
        with self.assertRaisesRegex(ValueError, "required"):
            summarize_amounts("H123B0001", Decimal("0"), history, current_internal_amount=Decimal("0"), current_external_amount=Decimal("0"))


if __name__ == "__main__":
    unittest.main()
