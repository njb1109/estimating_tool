import tempfile
import unittest
from pathlib import Path

from estimating_tool.model_adapter import (
    CandidateObservation,
    ModelOutputValidationError,
)
from estimating_tool.observations import ObservationType, Unit
from estimating_tool.plan_analysis import analyze_prepared_pages
from estimating_tool.plan_preprocessing import PreparedPage


class FakeAnalyzer:
    def analyze_page(
        self,
        page: PreparedPage,
    ) -> tuple[CandidateObservation, ...]:
        if page.source_page == 2:
            raise ModelOutputValidationError("Invalid model response.")
        return (
            CandidateObservation(
                observation_type=ObservationType.DIMENSION,
                value=20,
                unit=Unit.FEET,
                source_page=page.source_page,
                source_region=None,
                confidence=0.8,
                evidence_note="Visible dimension; verify in review.",
                model_version="fake-model",
            ),
        )


class AnalyzePreparedPagesTests(unittest.TestCase):
    def test_page_failure_does_not_discard_successful_candidates(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            source = Path(temp_dir) / "plans.pdf"
            pages = (
                PreparedPage(source, 1, Path(temp_dir) / "page1.png", 100, 100),
                PreparedPage(source, 2, Path(temp_dir) / "page2.png", 100, 100),
                PreparedPage(source, 3, Path(temp_dir) / "page3.png", 100, 100),
            )

            result = analyze_prepared_pages(pages, FakeAnalyzer())

        self.assertEqual(len(result.prepared_pages), 3)
        self.assertEqual(
            [candidate.source_page for candidate in result.candidates],
            [1, 3],
        )
        self.assertEqual(len(result.failures), 1)
        self.assertEqual(result.failures[0].source_page, 2)


if __name__ == "__main__":
    unittest.main()
