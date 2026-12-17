import unittest

from contract_core import CaseInput, PricingContractType, assemble_particulars


def minimal_case(**kwargs):
    values = dict(contract_number="H123B0001", initiator="initiator", site_code="H123", subcontractor="subcontractor", work_category="B")
    values.update(kwargs)
    return CaseInput(**values)


class ParticularsTests(unittest.TestCase):
    def test_minimal_core_generates_all_items_and_missing_list(self):
        draft = assemble_particulars(minimal_case())
        self.assertEqual(set(draft.items), set(range(1, 38)))
        self.assertIn(17, draft.missing_items)
        self.assertEqual(draft.items[17], "")
        self.assertIn(1, draft.missing_items)

    def test_item_17_is_independent_and_missing_amount_warns(self):
        draft = assemble_particulars(minimal_case(pricing_contract_type=PricingContractType.LUMP_SUM))
        self.assertEqual(draft.items[17], "總價承包")
        self.assertIn("Item 17 is selected", draft.warnings[0])

    def test_missing_subcontractor_or_invalid_number_blocks_generation(self):
        with self.assertRaisesRegex(ValueError, "subcontractor"):
            assemble_particulars(minimal_case(subcontractor=""))
        with self.assertRaises(ValueError):
            assemble_particulars(minimal_case(contract_number="bad"))

    def test_none_and_whitespace_are_missing_and_core_whitespace_is_rejected(self):
        draft = assemble_particulars(minimal_case(particulars={1: None, 2: "   "}))
        self.assertIn(1, draft.missing_items)
        self.assertIn(2, draft.missing_items)
        with self.assertRaisesRegex(ValueError, "initiator"):
            assemble_particulars(minimal_case(initiator="   "))


if __name__ == "__main__":
    unittest.main()
