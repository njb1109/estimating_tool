import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch

from estimating_tool.model_adapter import (
    LocalModelUnavailableError,
    ModelOutputValidationError,
)
from estimating_tool.qwen_runtime import Qwen3VLRuntime, parse_observation_response


class ParseObservationResponseTests(unittest.TestCase):
    def test_parses_json_array_and_markdown_fenced_json(self) -> None:
        response = '[{"observation_type":"dimension","value":12,"unit":"ft"}]'
        fenced = '```json\n[{"observation_type":"dimension","value":12,"unit":"ft"}]\n```'

        self.assertEqual(len(parse_observation_response(response)), 1)
        self.assertEqual(len(parse_observation_response(fenced)), 1)

    def test_rejects_prose_non_array_and_non_object_items(self) -> None:
        with self.assertRaises(ModelOutputValidationError):
            parse_observation_response("Here are the measurements.")
        with self.assertRaisesRegex(ModelOutputValidationError, "JSON array"):
            parse_observation_response('{"observation_type":"dimension"}')
        with self.assertRaisesRegex(ModelOutputValidationError, "JSON object"):
            parse_observation_response('["not an observation"]')

    def test_missing_local_weights_report_unavailable_model(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            with self.assertRaisesRegex(LocalModelUnavailableError, "model files are missing"):
                Qwen3VLRuntime(Path(temp_dir))

    def test_incomplete_vision_dependencies_report_install_instructions(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            model_path = Path(temp_dir)
            (model_path / "config.json").touch()
            (model_path / "model.safetensors").touch()

            with patch(
                "transformers.AutoProcessor.from_pretrained",
                side_effect=ImportError("torchvision is missing"),
            ):
                with self.assertRaisesRegex(
                    LocalModelUnavailableError,
                    "Local AI dependencies are incomplete",
                ):
                    Qwen3VLRuntime(model_path)


if __name__ == "__main__":
    unittest.main()
