import unittest

from contract_core import parse_contract_number


class ContractNumberTests(unittest.TestCase):
    def test_parses_valid_numbers(self):
        self.assertEqual(parse_contract_number("H123B0001").site_code, "H123")
        self.assertEqual(parse_contract_number("H123B0001").work_category, "B")
        self.assertEqual(parse_contract_number("H123B0001").sequence, "0001")
        self.assertEqual(parse_contract_number("M045C0028").site_code, "M045")

    def test_rejects_invalid_numbers_and_mismatch(self):
        for value in ("h123B0001", "H123D0001", "H12B0001", "H123B001"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_contract_number(value)
        with self.assertRaisesRegex(ValueError, "does not match"):
            parse_contract_number("H123B0001", "A")


if __name__ == "__main__":
    unittest.main()
