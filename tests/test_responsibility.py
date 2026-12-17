import unittest
from decimal import Decimal

from contract_core import Allocation, summarize_allocations, validate_allocations


class ResponsibilityTests(unittest.TestCase):
    def test_validates_and_summarizes_allocations(self):
        result = validate_allocations(
            [Allocation("業主", Decimal("50000")), Allocation("分判商", Decimal("30000"))],
            Decimal("80000"),
        )
        self.assertEqual(summarize_allocations(result), {"external": Decimal("50000"), "internal": Decimal("30000")})

    def test_rejects_wrong_sum_and_unknown_party(self):
        with self.assertRaises(ValueError):
            validate_allocations([Allocation("業主", Decimal("79999.99"))], Decimal("80000"))
        with self.assertRaisesRegex(ValueError, "Unknown responsibility"):
            validate_allocations([Allocation("未知", Decimal("1"))], Decimal("1"))

    def test_duplicate_party_allocations_are_merged(self):
        result = validate_allocations(
            [Allocation("業主", Decimal("2")), Allocation("業主", Decimal("3"))], Decimal("5")
        )
        self.assertEqual(result, {"業主": Decimal("5")})

    def test_signed_allocations_and_decimal_type_validation(self):
        result = validate_allocations(
            [Allocation("業主", Decimal("-50000")), Allocation("分判商", Decimal("-30000"))],
            Decimal("-80000"),
        )
        self.assertEqual(summarize_allocations(result), {"external": Decimal("-50000"), "internal": Decimal("-30000")})
        for bad_amount in (1.0, 1, "1", True):
            with self.subTest(value=bad_amount), self.assertRaisesRegex(ValueError, "Decimal"):
                validate_allocations([Allocation("業主", bad_amount)], Decimal("1"))
        with self.assertRaisesRegex(ValueError, "Decimal"):
            validate_allocations([], 1.0)


if __name__ == "__main__":
    unittest.main()
