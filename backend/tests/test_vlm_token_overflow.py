import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from app.services.model1_extraction.exceptions import ExtractionProviderError
from app.services.model1_extraction.parser import LabReportData
from app.services.model1_extraction.vlm_engine import (
    _RetryableOverflowError,
    _call_vlm_json,
    extract_lab_report_from_image,
)


def _sample_report() -> LabReportData:
    return LabReportData.model_validate(
        {
            "patient": {
                "name": "John Doe",
                "patient_id": "123",
                "date_of_birth": "1990-01-01",
                "gender": "M",
                "age": "35",
            },
            "metadata": {
                "report_date": "2026-01-01",
                "lab_name": "Test Lab",
                "ordering_physician": "Dr. Test",
                "specimen_type": "Blood",
                "collection_date": "2026-01-01",
                "accession_number": "ACC-1",
            },
            "panels": [
                {
                    "panel_name": "Chemistry",
                    "tests": [
                        {
                            "test_name": "Glucose",
                            "value": "95",
                            "unit": "mg/dL",
                            "reference_range": "70-100",
                            "flag": "normal",
                        }
                    ],
                }
            ],
            "notes": None,
        }
    )


class TestVlmTokenOverflow(unittest.IsolatedAsyncioTestCase):
    async def test_call_vlm_json_raises_retryable_on_length_finish_reason(self):
        response = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    finish_reason="length", message=SimpleNamespace(content='{"ok":true}')
                )
            ]
        )
        client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(create=AsyncMock(return_value=response))
            )
        )

        with self.assertRaises(_RetryableOverflowError):
            await _call_vlm_json(
                client=client,
                model="m",
                temperature=0.0,
                max_tokens=200,
                system_msg="s",
                user_content=[{"type": "text", "text": "u"}],
            )

    async def test_call_vlm_json_raises_retryable_on_context_bad_request(self):
        class FakeBadRequestError(Exception):
            pass

        client = SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=AsyncMock()))
        )
        client.chat.completions.create.side_effect = FakeBadRequestError(
            "maximum context length exceeded"
        )

        with patch(
            "app.services.model1_extraction.vlm_engine.openai.BadRequestError",
            FakeBadRequestError,
        ):
            with self.assertRaises(_RetryableOverflowError):
                await _call_vlm_json(
                    client=client,
                    model="m",
                    temperature=0.0,
                    max_tokens=200,
                    system_msg="s",
                    user_content=[{"type": "text", "text": "u"}],
                )

    async def test_extract_retries_and_succeeds_on_compact_prompt(self):
        report = _sample_report()
        prompt_mock = Mock()
        prompt_mock.render_system.return_value = "sys"
        prompt_mock.render_user.return_value = "usr"

        with (
            patch.dict(
                os.environ,
                {
                    "VLM_ENABLE_REVIEW_PASS": "false",
                    "VLM_COMPACT_PROMPT_TEMPLATE": "lab_report_compact",
                },
                clear=False,
            ),
            patch(
                "app.services.model1_extraction.vlm_engine.normalize_lab_upload_to_image_bytes",
                return_value=(b"img", "image/png", False),
            ),
            patch(
                "app.services.model1_extraction.vlm_engine.validate_image_bytes"
            ),
            patch(
                "app.services.model1_extraction.vlm_engine._mask_private_image_regions",
                return_value=(b"img", "image/png"),
            ),
            patch(
                "app.services.model1_extraction.vlm_engine.get_client",
                return_value=object(),
            ),
            patch(
                "app.services.model1_extraction.vlm_engine.load_prompt",
                return_value=prompt_mock,
            ) as load_prompt_mock,
            patch(
                "app.services.model1_extraction.vlm_engine._call_vlm_json_with_model_fallbacks",
                side_effect=[_RetryableOverflowError("overflow"), '{"ok": true}'],
            ),
            patch(
                "app.services.model1_extraction.vlm_engine.parse_vlm_json",
                return_value=report,
            ),
        ):
            result = await extract_lab_report_from_image(
                image_bytes=b"source-image",
                content_type="image/png",
            )

        self.assertIsInstance(result, LabReportData)
        self.assertIsNone(result.patient.name)
        self.assertEqual(load_prompt_mock.call_args_list[0].args[0], "lab_report")
        self.assertEqual(load_prompt_mock.call_args_list[1].args[0], "lab_report_compact")

    async def test_extract_raises_provider_error_after_retry_profiles_exhausted(self):
        with (
            patch.dict(os.environ, {"VLM_ENABLE_REVIEW_PASS": "false"}, clear=False),
            patch(
                "app.services.model1_extraction.vlm_engine.normalize_lab_upload_to_image_bytes",
                return_value=(b"img", "image/png", False),
            ),
            patch(
                "app.services.model1_extraction.vlm_engine.validate_image_bytes"
            ),
            patch(
                "app.services.model1_extraction.vlm_engine._mask_private_image_regions",
                return_value=(b"img", "image/png"),
            ),
            patch(
                "app.services.model1_extraction.vlm_engine.get_client",
                return_value=object(),
            ),
            patch(
                "app.services.model1_extraction.vlm_engine.load_prompt",
                return_value=Mock(render_system=Mock(return_value="s"), render_user=Mock(return_value="u")),
            ),
            patch(
                "app.services.model1_extraction.vlm_engine._call_vlm_json_with_model_fallbacks",
                side_effect=_RetryableOverflowError("overflow"),
            ),
        ):
            with self.assertRaises(ExtractionProviderError) as ctx:
                await extract_lab_report_from_image(
                    image_bytes=b"source-image",
                    content_type="image/png",
                )

        self.assertIn("token/context limits", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
