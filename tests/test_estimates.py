import unittest

from estimating_tool.estimates import build_estimate


def confirmed(name: str, value: str, unit: str) -> dict[str, object]:
    return {
        "name": name,
        "value": value,
        "unit": unit,
        "status": "Confirmed",
        "source_page": None,
        "source_path": None,
    }


class EstimateAcceptanceTests(unittest.TestCase):
    def test_concrete_slab_matches_specification_case_a(self) -> None:
        result = build_estimate(
            [
                confirmed("Slab length", "20", "ft"),
                confirmed("Slab width", "30", "ft"),
                confirmed("Slab thickness", "4", "in"),
            ]
        )

        self.assertTrue(result.can_finalize)
        line = result.lines[0]
        self.assertEqual(line.base_quantity, "200 ft³ / 7.41 yd³")
        self.assertEqual(line.final_quantity, "206 ft³ / 7.63 yd³")
        self.assertIn("apply 3% waste once", line.assumptions)

    def test_wall_framing_matches_specification_case_b(self) -> None:
        result = build_estimate(
            [
                confirmed("Wall length", "30", "ft"),
                confirmed("Stud spacing", "16", "in on center"),
            ]
        )

        self.assertTrue(result.can_finalize)
        self.assertEqual(
            [(line.item, line.base_quantity, line.final_quantity) for line in result.lines],
            [
                ("Wall studs", "24 pieces", "26 pieces"),
                ("Wall plates", "90 linear ft", "94.5 linear ft"),
            ],
        )

    def test_wall_sheathing_matches_specification_case_c(self) -> None:
        result = build_estimate(
            [
                confirmed("Footprint length", "30", "ft"),
                confirmed("Footprint width", "40", "ft"),
                confirmed("Wall height", "9", "ft"),
                confirmed("Sheet width", "4", "ft"),
                confirmed("Sheet length", "8", "ft"),
            ]
        )

        self.assertTrue(result.can_finalize)
        self.assertEqual(result.home_area, 1200)
        self.assertEqual(len(result.lines), 1)
        self.assertEqual(result.lines[0].base_quantity, "40 sheets")
        self.assertEqual(result.lines[0].final_quantity, "42 sheets")

    def test_roof_sheathing_matches_specification_case_d(self) -> None:
        result = build_estimate(
            [
                confirmed("Footprint length", "30", "ft"),
                confirmed("Footprint width", "40", "ft"),
                confirmed("Roof overhang", "2", "ft"),
                confirmed("Roof pitch", "6/12", "pitch"),
                confirmed("Sheet width", "4", "ft"),
                confirmed("Sheet length", "8", "ft"),
            ]
        )

        self.assertTrue(result.can_finalize)
        self.assertEqual(len(result.lines), 1)
        self.assertEqual(result.lines[0].base_quantity, "53 sheets")
        self.assertEqual(result.lines[0].final_quantity, "56 sheets")
        self.assertIn("1.118", result.lines[0].assumptions)

    def test_incomplete_and_uncertain_inputs_block_finalization(self) -> None:
        inputs = [
            confirmed("Slab length", "20", "ft"),
            {
                **confirmed("Slab width", "30", "ft"),
                "status": "Needs confirmation",
            },
            confirmed("Slab thickness", "4", "in"),
        ]

        result = build_estimate(inputs)

        self.assertFalse(result.can_finalize)
        self.assertEqual(result.lines[0].review_status, "Incomplete")
        self.assertIn("needs confirmation", result.lines[0].assumptions)


if __name__ == "__main__":
    unittest.main()
