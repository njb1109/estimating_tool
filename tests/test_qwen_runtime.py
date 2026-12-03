import unittest
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

from estimating_tool.model_adapter import (
    LocalModelUnavailableError,
    ModelOutputValidationError,
)
from estimating_tool.qwen_runtime import (
    Qwen3VLRuntime,
    _json_array_status,
    parse_observation_response,
)


class ParseObservationResponseTests(unittest.TestCase):
    def test_parses_json_array_and_markdown_fenced_json(self) -> None:
        response = '[{"observation_type":"dimension","value":12,"unit":"ft"}]'
        fenced = '```json\n[{"observation_type":"dimension","value":12,"unit":"ft"}]\n```'
        unclosed_fence = '```json\n[{"observation_type":"dimension","value":12,"unit":"ft"}]'

        self.assertEqual(len(parse_observation_response(response)), 1)
        self.assertEqual(len(parse_observation_response(fenced)), 1)
        self.assertEqual(len(parse_observation_response(unclosed_fence)), 1)

    def test_rejects_truncated_json_inside_unclosed_fence(self) -> None:
        with self.assertRaisesRegex(ModelOutputValidationError, "valid JSON"):
            parse_observation_response(
                '```json\n[{"observation_type":"dimension","value":12'
            )

    def test_counts_only_complete_json_objects_in_partial_array(self) -> None:
        response = '[{"evidence_note":"brace } in text"},{"value":{"nested":1}},{"value":'
        self.assertEqual(_json_array_status(response), (2, False))
        self.assertEqual(_json_array_status(response + "}]"), (3, True))

    def test_removes_exact_duplicate_observations(self) -> None:
        response = (
            '[{"observation_type":"dimension","value":"12","unit":"ft"},'
            '{"unit":"ft","value":"12","observation_type":"dimension"}]'
        )
        self.assertEqual(len(parse_observation_response(response)), 1)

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
        from transformers import GenerationConfig

        with tempfile.TemporaryDirectory() as temp_dir:
            model_path = Path(temp_dir)
            (model_path / "config.json").touch()
            (model_path / "model.safetensors").touch()

            with (
                patch(
                    "transformers.GenerationConfig.from_pretrained",
                    return_value=GenerationConfig(),
                ),
                patch(
                    "transformers.AutoProcessor.from_pretrained",
                    side_effect=ImportError("torchvision is missing"),
                ),
            ):
                with self.assertRaisesRegex(
                    LocalModelUnavailableError,
                    "Local AI dependencies are incomplete",
                ):
                    Qwen3VLRuntime(model_path)

    def test_selects_bfloat16_only_when_cpu_supports_it(self) -> None:
        import torch
        from transformers import GenerationConfig

        with tempfile.TemporaryDirectory() as temp_dir:
            model_path = Path(temp_dir)
            (model_path / "config.json").touch()
            (model_path / "model.safetensors").touch()

            for supported, expected_dtype in (
                (True, torch.bfloat16),
                (False, torch.float32),
            ):
                with self.subTest(supported=supported):
                    with patch.object(
                        torch.cpu,
                        "_is_avx512_bf16_supported",
                        return_value=supported,
                        create=True,
                    ):
                        with (
                            patch(
                                "transformers.GenerationConfig.from_pretrained",
                                return_value=GenerationConfig(),
                            ),
                            patch("transformers.AutoProcessor.from_pretrained"),
                            patch(
                                "transformers.Qwen3VLForConditionalGeneration.from_pretrained"
                            ) as model_load,
                        ):
                            Qwen3VLRuntime(model_path)

                    self.assertIs(
                        model_load.call_args.kwargs["dtype"],
                        expected_dtype,
                    )

    def test_greedy_generation_clears_sampling_only_config_values(self) -> None:
        from transformers import GenerationConfig

        with tempfile.TemporaryDirectory() as temp_dir:
            model_path = Path(temp_dir)
            (model_path / "config.json").touch()
            (model_path / "model.safetensors").touch()
            original_config = GenerationConfig(
                do_sample=True,
                temperature=0.7,
                top_p=0.8,
                top_k=20,
            )
            model = MagicMock()
            model.generation_config = original_config
            model.to.return_value = model

            with (
                patch(
                    "transformers.GenerationConfig.from_pretrained",
                    return_value=original_config,
                ),
                patch("transformers.AutoProcessor.from_pretrained"),
                patch(
                    "transformers.Qwen3VLForConditionalGeneration.from_pretrained",
                    return_value=model,
                ) as model_load,
            ):
                runtime = Qwen3VLRuntime(model_path)

        self.assertIsNot(runtime._generation_config, original_config)
        self.assertFalse(runtime._generation_config.do_sample)
        self.assertIsNone(runtime._generation_config.temperature)
        self.assertIsNone(runtime._generation_config.top_p)
        self.assertIsNone(runtime._generation_config.top_k)
        self.assertTrue(original_config.do_sample)
        self.assertEqual(original_config.temperature, 0.7)
        self.assertEqual(original_config.top_p, 0.8)
        self.assertEqual(original_config.top_k, 20)
        self.assertIs(
            model_load.call_args.kwargs["generation_config"],
            runtime._generation_config,
        )


if __name__ == "__main__":
    unittest.main()
