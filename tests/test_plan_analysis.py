import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import base64
import json

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter, QPdfWriter
from PySide6.QtWidgets import QApplication

from estimating_tool import plan_analysis
from estimating_tool.plan_analysis import (
    PlanAnalysisError,
    PreparedPlanPage,
    prepare_plan_page,
    request_claude_candidates,
)


@pytest.fixture
def qapp():
    return QApplication.instance() or QApplication([])


def _write_png(path, width=4096, height=2048):
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.white)
    assert image.save(str(path))


def test_prepare_image_resizes_without_changing_original(tmp_path, qapp):
    source = tmp_path / "large-plan.png"
    _write_png(source)
    original_size = source.stat().st_size

    prepared = prepare_plan_page(source, 1, source.name, 1)

    assert prepared.source_reference == "large-plan.png, page 1 (upload 1)"
    image = QImage.fromData(base64.b64decode(prepared.image_base64), "PNG")
    assert image.size().width() <= plan_analysis.MAX_PREPARED_PAGE_DIMENSION
    assert image.size().height() <= plan_analysis.MAX_PREPARED_PAGE_DIMENSION
    assert image.width() / image.height() == pytest.approx(2)
    assert source.stat().st_size == original_size


def test_prepare_pdf_page_resizes_and_preserves_requested_page_reference(tmp_path, qapp):
    source = tmp_path / "multi-page-plan.pdf"
    writer = QPdfWriter(str(source))
    painter = QPainter(writer)
    painter.drawText(100, 100, "First page")
    writer.newPage()
    painter.drawText(100, 100, "Second page")
    painter.end()
    del painter
    del writer

    prepared = prepare_plan_page(source, 7, source.name, 2, max_dimension=512)
    image = QImage.fromData(base64.b64decode(prepared.image_base64), "PNG")

    assert prepared.source_reference == "multi-page-plan.pdf, page 2 (upload 7)"
    assert image.width() <= 512
    assert image.height() <= 512
    assert not image.isNull()


def test_claude_request_contains_only_supplied_pages_and_returns_unconfirmed_candidates(
    monkeypatch,
):
    page = PreparedPlanPage(12, "foundation.pdf", 3, "approved-image")
    response_text = json.dumps({
        "observations": [{
            "source_page": page.source_reference,
            "name": "Footing width",
            "value": "24",
            "unit": "in",
            "evidence_note": "Callout beside footing section.",
            "uncertainty_status": "not_uncertain",
        }, {
            "source_page": page.source_reference,
            "name": "Unsupported metric note",
            "value": "2",
            "unit": "meters",
            "evidence_note": "Visible dimension label.",
            "uncertainty_status": "uncertain",
        }],
    })
    api_response = json.dumps({
        "content": [{"type": "text", "text": response_text}],
    }).encode("utf-8")
    captured = {}

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def read(self):
            return api_response

    def fake_urlopen(request, timeout):
        captured["request"] = request
        captured["timeout"] = timeout
        return Response()

    monkeypatch.setattr(plan_analysis, "_open_anthropic_request", fake_urlopen)

    candidates = request_claude_candidates([page], "test-api-key", "test-model")

    sent = json.loads(captured["request"].data)
    sent_content = sent["messages"][0]["content"]
    sent_images = [part for part in sent_content if part["type"] == "image"]
    assert sent["model"] == "test-model"
    assert captured["timeout"] == 60
    assert len(sent_images) == 1
    assert sent_images[0]["source"]["data"] == "approved-image"
    assert page.source_reference in [
        part["text"] for part in sent_content if part["type"] == "text"
    ]
    assert captured["request"].get_header("X-api-key") == "test-api-key"
    assert candidates[0]["source_plan_id"] == 12
    assert candidates[0]["status"] == "unconfirmed"
    assert candidates[0]["unit"] == "in"
    assert candidates[0]["validation_error"] == ""
    assert candidates[1]["status"] == "unconfirmed"
    assert candidates[1]["validation_error"]
    assert candidates[1]["uncertainty_status"] == "uncertain"


@pytest.mark.parametrize("response_text", [
    "not json",
    '{"wrong_shape":[]}',
    '{"observations":[{"source_page":[],"name":"x","value":1,'
    '"unit":"ft","evidence_note":"visible","uncertainty_status":"uncertain"}]}',
])
def test_claude_rejects_malformed_or_unmatched_observations(monkeypatch, response_text):
    page = PreparedPlanPage(1, "plan.png", 1, "image")
    api_response = json.dumps({
        "content": [{"type": "text", "text": response_text}],
    }).encode("utf-8")

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def read(self):
            return api_response

    monkeypatch.setattr(plan_analysis, "_open_anthropic_request",
                         lambda *_args, **_kwargs: Response())

    with pytest.raises(PlanAnalysisError):
        request_claude_candidates([page], "test-api-key", "test-model")


def test_api_authentication_error_is_reported_without_response_body(monkeypatch):
    import urllib.error

    def reject_request(*_args, **_kwargs):
        raise urllib.error.HTTPError(
            plan_analysis.ANTHROPIC_MESSAGES_URL,
            401,
            "Unauthorized",
            {},
            None,
        )

    monkeypatch.setattr(plan_analysis, "_open_anthropic_request", reject_request)
    with pytest.raises(plan_analysis.CredentialStoreError, match="rejected the API key"):
        request_claude_candidates(
            [PreparedPlanPage(1, "plan.png", 1, "image")],
            "invalid-api-key",
        )


def test_unsupported_file_type_is_rejected_before_preparation(tmp_path):
    source = tmp_path / "plan.tiff"
    source.write_bytes(b"not a plan")
    with pytest.raises(PlanAnalysisError, match="Unsupported plan file type"):
        prepare_plan_page(source, 1, source.name, 1)
