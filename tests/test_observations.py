import unittest
from fractions import Fraction

from estimating_tool.observations import (
    CandidateObservation,
    ObservationType,
    ObservationValidationError,
    Unit,
    validate_observation,
)


class ValidateObservationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.valid_observation = {
            "observation_type": "dimension",
            "value": 20,
            "unit": "ft",
            "source_page": 2,
            "source_region": {"x0": 0.1, "y0": 0.2, "x1": 0.4, "y1": 0.5},
            "confidence": 0.92,
            "evidence_note": "Dimension callout near the north wall.",
            "model_version": "local-model-test",
        }

    def test_valid_observation_is_parsed_as_unconfirmed_candidate(self) -> None:
        candidate = validate_observation(self.valid_observation)

        self.assertIsInstance(candidate, CandidateObservation)
        self.assertEqual(candidate.observation_type, ObservationType.DIMENSION)
        self.assertEqual(candidate.value, 20)
        self.assertEqual(candidate.unit, Unit.FEET)
        self.assertEqual(candidate.source_page, 2)
        self.assertEqual(candidate.confidence, 0.92)
        self.assertEqual(candidate.source_region.x0, 0.1)
        self.assertFalse(hasattr(candidate, "confirmed"))

    def test_material_callout_can_be_unitless(self) -> None:
        observation = dict(self.valid_observation)
        observation.update(
            observation_type="material_callout",
            value="362S162-33",
            unit=None,
        )

        candidate = validate_observation(observation)

        self.assertEqual(candidate.value, "362S162-33")
        self.assertIsNone(candidate.unit)

    def test_normalizes_real_values_to_supported_numeric_types(self) -> None:
        observation = dict(self.valid_observation, value=Fraction(1, 2))

        candidate = validate_observation(observation)

        self.assertIs(type(candidate.value), float)
        self.assertEqual(candidate.value, 0.5)

    def test_rejects_missing_or_unsupported_fields(self) -> None:
        missing = dict(self.valid_observation)
        del missing["evidence_note"]
        unsupported = dict(self.valid_observation, project_data="not allowed")

        with self.assertRaisesRegex(ObservationValidationError, "Missing required fields"):
            validate_observation(missing)
        with self.assertRaisesRegex(ObservationValidationError, "Unsupported fields"):
            validate_observation(unsupported)

    def test_rejects_metric_units_and_invalid_confidence(self) -> None:
        metric = dict(self.valid_observation, unit="m")
        invalid_confidence = dict(self.valid_observation, confidence=1.1)

        with self.assertRaisesRegex(ObservationValidationError, "US customary"):
            validate_observation(metric)
        with self.assertRaisesRegex(ObservationValidationError, "confidence"):
            validate_observation(invalid_confidence)

    def test_rejects_invalid_page_and_source_region(self) -> None:
        invalid_page = dict(self.valid_observation, source_page=0)
        invalid_region = dict(
            self.valid_observation,
            source_region={"x0": 0.5, "y0": 0.2, "x1": 0.4, "y1": 0.8},
        )

        with self.assertRaisesRegex(ObservationValidationError, "source_page"):
            validate_observation(invalid_page)
        with self.assertRaisesRegex(ObservationValidationError, "positive width"):
            validate_observation(invalid_region)


if __name__ == "__main__":
    unittest.main()
