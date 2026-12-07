import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import base64
import json
import sys
from types import SimpleNamespace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter, QPdfWriter
from PySide6.QtWidgets import QApplication

from estimating_tool import plan_analysis
from estimating_tool.plan_analysis import (
    PlanAnalysisError,
    PreparedPlanPage,
    prepare_plan_page,
    request_copilot_candidates,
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


def test_copilot_request_contains_only_supplied_pages_and_returns_unconfirmed_candidates(
    monkeypatch,
):
    page = PreparedPlanPage(12, "foundation.pdf", 3, "approved-image")
    response_text = json.dumps({
        "observations": [{
            "source_page": page.source_reference,
            "name": "Footing width",
            "value": "24",
            "unit": "in",
            "evidence_note": "Visible callout near footing section " * 8,
            "uncertainty_status": "not_uncertain",
        }, {
            "source_page": page.source_reference,
            "name": "Unsupported metric note",
            "value": "2",
            "unit": "meters",
            "evidence_note": "Visible dimension label.",
            "uncertainty_status": "uncertain",
        }],
        "page_floors": [{
            "source_page": page.source_reference,
            "floor_label": "First floor",
            "evidence_note": "First floor label near title.",
            "uncertainty_status": "not_uncertain",
        }],
    })
    captured = {}

    class FakeSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def send_and_wait(self, prompt, attachments, timeout):
            captured["prompt"] = prompt
            captured["attachments"] = attachments
            captured["timeout"] = timeout
            return SimpleNamespace(data=SimpleNamespace(content=response_text))

    class FakeClient:
        def __init__(self, mode):
            captured["mode"] = mode

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def get_auth_status(self):
            return SimpleNamespace(is_authenticated=True)

        async def create_session(self, model, tools):
            captured["model"] = model
            captured["tools"] = tools
            return FakeSession()

    monkeypatch.setitem(
        sys.modules, "copilot", SimpleNamespace(CopilotClient=FakeClient)
    )

    result = request_copilot_candidates([page], "test-model")
    candidates = result["observations"]

    assert captured["mode"] == "coding-agent"
    assert captured["model"] == "test-model"
    assert captured["tools"] == {"available_tools": []}
    assert captured["prompt"].count(page.source_reference) == 1
    assert captured["timeout"] == 60
    assert len(captured["attachments"]) == 1
    assert captured["attachments"][0] == {
        "type": "blob",
        "data": "approved-image",
        "mimeType": "image/png",
        "displayName": page.source_reference,
    }
    assert candidates[0]["source_plan_id"] == 12
    assert candidates[0]["status"] == "unconfirmed"
    assert candidates[0]["unit"] == "in"
    assert len(candidates[0]["evidence"]) <= plan_analysis.MAX_EVIDENCE_NOTE_LENGTH
    assert len(candidates[0]["evidence"].split()) <= (
        plan_analysis.MAX_EVIDENCE_NOTE_WORDS
    )
    assert result["floor_suggestions"][0]["floor_label"] == "First floor"
    assert result["floor_suggestions"][0]["page_number"] == 3
    assert "Do not infer a floor from page order" in captured["prompt"]
    assert candidates[0]["evidence"].endswith("...")
    assert candidates[0]["validation_error"] == ""
    assert "no more than 8 words" in captured["prompt"]
    assert candidates[1]["status"] == "unconfirmed"
    assert candidates[1]["validation_error"]
    assert candidates[1]["uncertainty_status"] == "uncertain"


def test_missing_copilot_sdk_reports_active_interpreter_and_install_command(monkeypatch):
    monkeypatch.setitem(sys.modules, "copilot", None)

    with pytest.raises(PlanAnalysisError) as error:
        request_copilot_candidates(
            [PreparedPlanPage(1, "plan.png", 1, "image")],
            "test-model",
        )

    message = str(error.value)
    assert sys.executable in message
    assert "-m pip install -r" in message
    assert "requirements.txt" in message


def test_unauthenticated_copilot_cli_reports_login_command_and_skips_session(
    monkeypatch,
):
    class FakeClient:
        def __init__(self, mode):
            assert mode == "coding-agent"

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def get_auth_status(self):
            return SimpleNamespace(is_authenticated=False)

        async def create_session(self, **_kwargs):
            pytest.fail("Must not create a model session when Copilot is signed out.")

    monkeypatch.setitem(
        sys.modules, "copilot", SimpleNamespace(CopilotClient=FakeClient)
    )

    with pytest.raises(PlanAnalysisError, match="copilot login"):
        request_copilot_candidates(
            [PreparedPlanPage(1, "plan.png", 1, "image")],
            "test-model",
        )


def test_missing_session_auth_error_gives_copilot_login_guidance(monkeypatch):
    class FakeClient:
        def __init__(self, mode):
            assert mode == "coding-agent"

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def get_auth_status(self):
            return SimpleNamespace(is_authenticated=True)

        async def create_session(self, **_kwargs):
            raise RuntimeError(
                "Session was not created with authentication info or custom provider"
            )

    monkeypatch.setitem(
        sys.modules, "copilot", SimpleNamespace(CopilotClient=FakeClient)
    )

    with pytest.raises(PlanAnalysisError, match="copilot login"):
        request_copilot_candidates(
            [PreparedPlanPage(1, "plan.png", 1, "image")],
            "test-model",
        )


@pytest.mark.parametrize("response_text", [
    "not json",
    '{"wrong_shape":[]}',
    '{"observations":[{"source_page":[],"name":"x","value":1,'
    '"unit":"ft","evidence_note":"visible","uncertainty_status":"uncertain"}]}',
])
def test_copilot_rejects_malformed_or_unmatched_observations(monkeypatch, response_text):
    page = PreparedPlanPage(1, "plan.png", 1, "image")
    class FakeSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def send_and_wait(self, *_args, **_kwargs):
            return SimpleNamespace(data=SimpleNamespace(content=response_text))

    class FakeClient:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def get_auth_status(self):
            return SimpleNamespace(is_authenticated=True)

        async def create_session(self, **_kwargs):
            return FakeSession()

    monkeypatch.setitem(
        sys.modules, "copilot", SimpleNamespace(CopilotClient=FakeClient)
    )

    with pytest.raises(PlanAnalysisError, match="Copilot"):
        request_copilot_candidates([page], "test-model")


def test_unsupported_file_type_is_rejected_before_preparation(tmp_path):
    source = tmp_path / "plan.tiff"
    source.write_bytes(b"not a plan")
    with pytest.raises(PlanAnalysisError, match="Unsupported plan file type"):
        prepare_plan_page(source, 1, source.name, 1)
