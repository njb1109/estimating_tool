import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import ANY, Mock, patch

import numpy as np
from PIL import Image

from estimating_tool.model_adapter import (
    LocalModelTimeoutError,
    LocalModelUnavailableError,
    ModelOutputValidationError,
)
from estimating_tool.qwen_runtime import (
    DEFAULT_MODEL_PATH,
    MODEL_REPOSITORY,
    MODEL_REVISION,
    Qwen3VLRuntime,
    parse_observation_response,
)


_OBSERVATION_RESPONSE = (
    '[{"observation_type":"dimension","value":"20","unit":"ft",'
    '"confidence":0.8,"evidence_note":"Visible dimension label"}]'
)


class ParseObservationResponseTests(unittest.TestCase):
    def test_parses_json_array_and_markdown_fenced_json(self) -> None:
        fenced = f"```json\n{_OBSERVATION_RESPONSE}\n```"
        unclosed_fence = f"```json\n{_OBSERVATION_RESPONSE}"

        self.assertEqual(len(parse_observation_response(_OBSERVATION_RESPONSE)), 1)
        self.assertEqual(len(parse_observation_response(fenced)), 1)
        self.assertEqual(len(parse_observation_response(unclosed_fence)), 1)

    def test_rejects_truncated_json_inside_unclosed_fence(self) -> None:
        with self.assertRaisesRegex(ModelOutputValidationError, "valid JSON"):
            parse_observation_response(
                '```json\n[{"observation_type":"dimension","value":12'
            )

    def test_rejects_prose_non_array_and_non_object_items(self) -> None:
        with self.assertRaises(ModelOutputValidationError):
            parse_observation_response("Here are the measurements.")
        with self.assertRaisesRegex(ModelOutputValidationError, "JSON array"):
            parse_observation_response('{"observation_type":"dimension"}')
        with self.assertRaisesRegex(ModelOutputValidationError, "JSON object"):
            parse_observation_response('["not an observation"]')

    def test_rejects_more_than_eight_observations(self) -> None:
        observations = "[" + ",".join(
            f'{{"value":{value}}}' for value in range(9)
        ) + "]"

        with self.assertRaisesRegex(ModelOutputValidationError, "more than 8"):
            parse_observation_response(observations)


class OpenVINOQwenRuntimeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.model_path = Path(self.temp_dir.name) / "model"
        self.model_path.mkdir()
        self.image_path = Path(self.temp_dir.name) / "page.png"
        Image.new("RGB", (32, 24), color="white").save(self.image_path)
        self._create_model_files(self.model_path)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    @staticmethod
    def _create_model_files(model_path: Path) -> None:
        for filename in (
            "config.json",
            "openvino_language_model.xml",
            "openvino_vision_embeddings_model.xml",
            "openvino_vision_embeddings_merger_model.xml",
        ):
            (model_path / filename).touch()

    @staticmethod
    def _fake_openvino_modules(pipeline: Mock) -> tuple[object, object, Mock]:
        class FakeChatHistory(list[dict[str, str]]):
            pass

        class FakeGenerationConfig:
            do_sample = True
            max_new_tokens = 0

        tensor = Mock(side_effect=lambda image: image)
        openvino = SimpleNamespace(Tensor=tensor)
        openvino_genai = SimpleNamespace(
            VLMPipeline=Mock(return_value=pipeline),
            ChatHistory=FakeChatHistory,
            GenerationConfig=FakeGenerationConfig,
        )
        return openvino, openvino_genai, tensor

    def test_model_uses_pinned_int4_openvino_weights(self) -> None:
        self.assertEqual(
            MODEL_REPOSITORY,
            "OpenVINO/Qwen3-VL-2B-Instruct-int4-ov",
        )
        self.assertEqual(
            MODEL_REVISION,
            "f7fb2837b4729a3d322bf33eb285872511d6cd08",
        )
        self.assertEqual(
            DEFAULT_MODEL_PATH.name,
            "qwen3-vl-2b-instruct-int4-ov",
        )

    def test_loads_cpu_pipeline_and_generates_from_a_local_image(self) -> None:
        pipeline = Mock()
        pipeline.generate.return_value = SimpleNamespace(
            texts=[_OBSERVATION_RESPONSE]
        )
        openvino, openvino_genai, tensor = self._fake_openvino_modules(pipeline)

        with patch.dict(
            sys.modules,
            {"openvino": openvino, "openvino_genai": openvino_genai},
        ):
            runtime = Qwen3VLRuntime(self.model_path)
            observations = runtime.extract_observations(self.image_path, 30)

        openvino_genai.VLMPipeline.assert_called_once_with(
            str(self.model_path),
            "CPU",
        )
        self.assertEqual(len(observations), 1)
        self.assertEqual(tensor.call_count, 1)
        image_array = tensor.call_args.args[0]
        self.assertIsInstance(image_array, np.ndarray)
        self.assertEqual(image_array.shape, (24, 32, 3))

        history, = pipeline.generate.call_args.args
        self.assertEqual(history, [{"role": "user", "content": ANY}])
        config = pipeline.generate.call_args.kwargs["generation_config"]
        self.assertFalse(config.do_sample)
        self.assertEqual(config.max_new_tokens, 512)
        self.assertFalse(pipeline.generate.call_args.kwargs["streamer"]("chunk"))

    def test_missing_quantized_model_reports_download_command(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            with self.assertRaisesRegex(
                LocalModelUnavailableError,
                "tools.download_local_model",
            ):
                Qwen3VLRuntime(Path(temp_dir))

    def test_missing_openvino_runtime_reports_install_command(self) -> None:
        with patch.dict(
            sys.modules,
            {"openvino": None, "openvino_genai": None},
        ):
            with self.assertRaisesRegex(
                LocalModelUnavailableError,
                "requirements-local-ai.txt",
            ):
                Qwen3VLRuntime(self.model_path)

    def test_streamer_stops_generation_when_deadline_expires(self) -> None:
        pipeline = Mock()
        pipeline.generate.side_effect = (
            lambda *args, streamer, **kwargs: (
                self.assertTrue(streamer("partial")),
                SimpleNamespace(texts=["[]"]),
            )[1]
        )
        openvino, openvino_genai, _ = self._fake_openvino_modules(pipeline)

        with (
            patch.dict(
                sys.modules,
                {"openvino": openvino, "openvino_genai": openvino_genai},
            ),
            patch(
                "estimating_tool.qwen_runtime.time.monotonic",
                side_effect=(1.0, 2.0),
            ),
        ):
            runtime = Qwen3VLRuntime(self.model_path)
            with self.assertRaisesRegex(LocalModelTimeoutError, "time limit"):
                runtime.extract_observations(self.image_path, 0.5)


if __name__ == "__main__":
    unittest.main()
