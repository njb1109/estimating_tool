import tempfile
import unittest
from pathlib import Path

from estimating_tool.model_adapter import (
    DEFAULT_LOCAL_MODEL_TIMEOUT_SECONDS,
    LocalModelAdapter,
    LocalModelTimeoutError,
    LocalModelUnavailableError,
    ModelOutputValidationError,
    NetworkAccessNotDisabledError,
)
from estimating_tool.plan_preprocessing import PreparedPage


class FakeLocalRuntime:
    model_version = "local-model-test"
    network_access_disabled = True

    def __init__(self, response: object) -> None:
        self.response = response
        self.called_with: tuple[Path, float] | None = None

    def extract_observations(self, image_path: Path, timeout_seconds: float) -> object:
        self.called_with = (image_path, timeout_seconds)
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


class LocalModelAdapterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.image_path = Path(self.temp_dir.name) / "prepared.png"
        self.image_path.write_bytes(b"prepared page")
        self.page = PreparedPage(
            source_path=Path(self.temp_dir.name) / "plans.pdf",
            source_page=2,
            image_path=self.image_path,
            width=100,
            height=100,
        )
        self.observation = {
            "observation_type": "dimension",
            "value": 20,
            "unit": "ft",
            "source_page": 2,
            "confidence": 0.9,
            "evidence_note": "Dimension label visible on plan.",
            "model_version": "local-model-test",
        }

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_adapter_passes_only_page_path_and_returns_validated_candidates(self) -> None:
        runtime = FakeLocalRuntime([self.observation])
        adapter = LocalModelAdapter(runtime, timeout_seconds=30)

        result = adapter.analyze_page(self.page)

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].source_page, 2)
        self.assertEqual(runtime.called_with, (self.image_path, 30))
        self.assertFalse(hasattr(result[0], "confirmed"))
        self.assertIn("uncalibrated", result[0].evidence_note)

    def test_adapter_uses_extended_local_inference_timeout_by_default(self) -> None:
        runtime = FakeLocalRuntime([])

        LocalModelAdapter(runtime).analyze_page(self.page)

        self.assertEqual(
            runtime.called_with,
            (self.image_path, DEFAULT_LOCAL_MODEL_TIMEOUT_SECONDS),
        )

    def test_adapter_rejects_wrong_page_or_model_version(self) -> None:
        wrong_page = dict(self.observation, source_page=1)
        with self.assertRaisesRegex(ModelOutputValidationError, "expected 2"):
            LocalModelAdapter(FakeLocalRuntime([wrong_page])).analyze_page(self.page)

        wrong_model = dict(self.observation, model_version="another-model")
        with self.assertRaisesRegex(ModelOutputValidationError, "model_version"):
            LocalModelAdapter(FakeLocalRuntime([wrong_model])).analyze_page(self.page)

    def test_adapter_rejects_malformed_observations_and_unstructured_output(self) -> None:
        malformed = dict(self.observation, unit="m")
        with self.assertRaisesRegex(ModelOutputValidationError, "US customary"):
            LocalModelAdapter(FakeLocalRuntime([malformed])).analyze_page(self.page)
        with self.assertRaisesRegex(ModelOutputValidationError, "sequence"):
            LocalModelAdapter(FakeLocalRuntime({"observation": self.observation})).analyze_page(
                self.page
            )

    def test_adapter_requires_offline_runtime_and_positive_timeout(self) -> None:
        runtime = FakeLocalRuntime([])
        runtime.network_access_disabled = False
        with self.assertRaises(NetworkAccessNotDisabledError):
            LocalModelAdapter(runtime)
        with self.assertRaisesRegex(ValueError, "timeout_seconds"):
            LocalModelAdapter(FakeLocalRuntime([]), timeout_seconds=0)

    def test_adapter_preserves_explicit_unavailable_and_timeout_errors(self) -> None:
        with self.assertRaises(LocalModelUnavailableError):
            LocalModelAdapter(
                FakeLocalRuntime(LocalModelUnavailableError("Model not installed"))
            ).analyze_page(self.page)
        with self.assertRaises(LocalModelTimeoutError):
            LocalModelAdapter(
                FakeLocalRuntime(LocalModelTimeoutError("Timed out"))
            ).analyze_page(self.page)


if __name__ == "__main__":
    unittest.main()
