import asyncio
import base64
import json
import math
import sys
import textwrap
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QSize, Qt
from PySide6.QtGui import QImageReader
from PySide6.QtPdf import QPdfDocument


DEFAULT_MODEL = "auto"
MAX_PREPARED_PAGE_DIMENSION = 2048
MAX_EVIDENCE_NOTE_LENGTH = 120
MAX_EVIDENCE_NOTE_WORDS = 8
SUPPORTED_UNITS = {
    "ft", "foot", "feet", "in", "inch", "inches", "ft²", "sq ft", "square feet",
    "ft³", "cu ft", "cubic feet", "yd³", "cu yd", "cubic yards", "lb", "lbs",
    "pound", "pounds", "bf", "board feet", "lf", "linear ft", "linear feet",
    "piece", "pieces", "sheet", "sheets",
}


class PlanAnalysisError(Exception):
    pass


@dataclass(frozen=True)
class PreparedPlanPage:
    plan_id: int
    source_name: str
    page_number: int
    image_base64: str
    media_type: str = "image/png"

    @property
    def source_reference(self):
        return (
            f"{self.source_name}, page {self.page_number} "
            f"(upload {self.plan_id})"
        )


def _fit_size(width, height, max_dimension):
    if width <= 0 or height <= 0:
        raise PlanAnalysisError("The selected plan page has invalid image dimensions.")
    scale = min(1.0, max_dimension / max(width, height))
    return QSize(max(1, round(width * scale)), max(1, round(height * scale)))


def _image_to_base64(image):
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(buffer, "PNG"):
        buffer.close()
        raise PlanAnalysisError("Unable to encode the selected plan page as PNG.")
    encoded = base64.b64encode(bytes(buffer.data())).decode("ascii")
    buffer.close()
    return encoded


def prepare_plan_page(file_path, plan_id, source_name, page_number,
                      max_dimension=MAX_PREPARED_PAGE_DIMENSION):
    path = Path(file_path)
    if page_number < 1:
        raise PlanAnalysisError(f"Invalid page number for {source_name}.")
    if max_dimension < 1:
        raise ValueError("The prepared-page maximum dimension must be positive.")

    if path.suffix.lower() == ".pdf":
        document = QPdfDocument(None)
        try:
            result = document.load(str(path))
            if result != QPdfDocument.Error.None_:
                raise PlanAnalysisError(f"Unable to read PDF file {source_name}.")
            page_index = page_number - 1
            if page_index >= document.pageCount():
                raise PlanAnalysisError(
                    f"Page {page_number} is not available in {source_name}."
                )
            points = document.pagePointSize(page_index)
            size = _fit_size(points.width(), points.height(), max_dimension)
            image = document.render(page_index, size)
            if image.isNull():
                raise PlanAnalysisError(
                    f"Unable to prepare page {page_number} of {source_name}."
                )
        finally:
            document.close()
    elif path.suffix.lower() in {".png", ".jpg", ".jpeg"}:
        reader = QImageReader(str(path))
        reader.setAutoTransform(True)
        if page_number > 1 and not reader.jumpToImage(page_number - 1):
            raise PlanAnalysisError(
                f"Page {page_number} is not available in {source_name}."
            )
        source_size = reader.size()
        if source_size.isValid():
            target_size = _fit_size(
                source_size.width(), source_size.height(), max_dimension
            )
            if target_size != source_size:
                reader.setScaledSize(target_size)
        image = reader.read()
        if image.isNull():
            raise PlanAnalysisError(
                f"Unable to prepare {source_name}: {reader.errorString()}"
            )
        if image.width() > max_dimension or image.height() > max_dimension:
            image = image.scaled(
                QSize(max_dimension, max_dimension),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
    else:
        raise PlanAnalysisError(f"Unsupported plan file type: {path.suffix or 'unknown'}")

    return PreparedPlanPage(
        plan_id=plan_id,
        source_name=source_name,
        page_number=page_number,
        image_base64=_image_to_base64(image),
    )


def _supported_unit(unit):
    return unit.strip().lower() in SUPPORTED_UNITS


def _decode_candidates(response_text, pages):
    try:
        payload = json.loads(response_text)
    except json.JSONDecodeError as error:
        raise PlanAnalysisError(
            "Copilot returned a malformed response; no candidates were saved."
        ) from error
    if not isinstance(payload, dict) or not isinstance(payload.get("observations"), list):
        raise PlanAnalysisError(
            "Copilot returned an unsupported response shape; no candidates were saved."
        )

    page_by_reference = {page.source_reference: page for page in pages}
    candidates = []
    for observation in payload["observations"]:
        if not isinstance(observation, dict):
            raise PlanAnalysisError(
                "Copilot returned an unsupported observation; no candidates were saved."
            )
        name = observation.get("name")
        value = observation.get("value")
        unit = observation.get("unit")
        evidence = observation.get("evidence_note")
        uncertainty = observation.get("uncertainty_status")
        source_reference = observation.get("source_page")
        if (
            not isinstance(name, str) or not name.strip()
            or isinstance(value, bool) or not isinstance(value, (str, int, float))
            or not isinstance(unit, str) or not unit.strip()
            or not isinstance(evidence, str) or not evidence.strip()
            or not isinstance(uncertainty, str)
            or uncertainty not in {"uncertain", "not_uncertain"}
            or not isinstance(source_reference, str)
            or source_reference not in page_by_reference
        ):
            raise PlanAnalysisError(
                "Copilot returned an incomplete or unsupported observation; "
                "no candidates were saved."
            )
        if isinstance(value, float) and not math.isfinite(value):
            raise PlanAnalysisError(
                "Copilot returned a non-finite measurement; no candidates were saved."
            )
        source_page = page_by_reference[source_reference]
        validation_error = (
            "" if _supported_unit(unit)
            else f"Unsupported or non-US customary unit: {unit}"
        )
        evidence_note = textwrap.shorten(
            evidence.strip(),
            width=MAX_EVIDENCE_NOTE_LENGTH,
            placeholder="...",
        )
        evidence_words = evidence_note.split()
        if len(evidence_words) > MAX_EVIDENCE_NOTE_WORDS:
            evidence_note = " ".join(
                evidence_words[:MAX_EVIDENCE_NOTE_WORDS - 1]
            ) + "..."
        candidates.append({
            "source_plan_id": source_page.plan_id,
            "source_page": source_reference,
            "name": name.strip(),
            "value": str(value),
            "unit": unit.strip(),
            "evidence": evidence_note,
            "uncertainty_status": uncertainty,
            "validation_error": validation_error,
            "status": "unconfirmed",
        })
    page_floors = payload.get("page_floors", [])
    if not isinstance(page_floors, list):
        raise PlanAnalysisError(
            "Copilot returned unsupported page floor suggestions."
        )
    floor_suggestions = []
    for suggestion in page_floors:
        if not isinstance(suggestion, dict):
            raise PlanAnalysisError(
                "Copilot returned unsupported page floor suggestions."
            )
        source_reference = suggestion.get("source_page")
        floor_label = suggestion.get("floor_label")
        evidence = suggestion.get("evidence_note")
        uncertainty = suggestion.get("uncertainty_status")
        if (
            not isinstance(source_reference, str)
            or source_reference not in page_by_reference
            or not isinstance(floor_label, str)
            or not isinstance(evidence, str)
            or not isinstance(uncertainty, str)
            or uncertainty not in {"uncertain", "not_uncertain"}
        ):
            raise PlanAnalysisError(
                "Copilot returned incomplete page floor suggestions."
            )
        floor_suggestions.append({
            "source_plan_id": page_by_reference[source_reference].plan_id,
            "page_number": page_by_reference[source_reference].page_number,
            "source_page": source_reference,
            "floor_label": floor_label.strip(),
            "evidence": textwrap.shorten(
                evidence.strip(),
                width=MAX_EVIDENCE_NOTE_LENGTH,
                placeholder="...",
            ),
            "uncertainty_status": uncertainty,
        })
    return {
        "observations": candidates,
        "floor_suggestions": floor_suggestions,
    }


def request_copilot_candidates(pages, model=DEFAULT_MODEL, timeout=60):
    if not pages:
        raise PlanAnalysisError("Select at least one prepared plan page.")
    if not model or not model.strip():
        raise PlanAnalysisError("Enter a GitHub Copilot model name in local settings.")

    attachments = []
    source_references = []
    for page in pages:
        source_references.append(page.source_reference)
        attachments.append({
            "type": "blob",
            "data": page.image_base64,
            "mimeType": page.media_type,
            "displayName": page.source_reference,
        })

    prompt = (
        "Inspect only visible text and measurements in the attached residential "
        "construction plan pages. Do not infer hidden or missing dimensions, perform "
        "structural design, confirm any measurement, or calculate material quantities. "
        "When clearly shown, name an outside house width as 'Footprint width', "
        "the exterior wall length/run as 'Footprint length', wall height as "
        "'Wall height', stud spacing as 'Stud spacing', slab thickness as "
        "'Slab thickness', roof overhang as 'Roof overhang', and roof pitch rise "
        "as 'Roof pitch rise'. If visible, also name framing lumber nominal "
        "thickness and width as 'Nominal framing lumber thickness' and "
        "'Nominal framing lumber width'. If the plan distinguishes footprint length and "
        "width, preserve each respective axis. Do not guess a dimension's "
        "orientation or type when the plan does not show it clearly; preserve the "
        "visible wording and mark it uncertain. "
        "Keep each evidence_note to a concise visible clue of no more than 8 words. "
        "For each attached page, also suggest a floor label only when visible "
        "(for example basement, first floor, or second floor); otherwise use an "
        "empty label and mark uncertain. Do not infer a floor from page order. "
        "Return only valid JSON with this shape: "
        '{"observations":[{"source_page":"exact supplied reference","name":"visible '
        'measurement or callout","value":"literal visible value","unit":"US customary '
        'unit or the printed unit","evidence_note":"short clue, at most 8 words",'
        '"uncertainty_status":"uncertain or not_uncertain"}],'
        '"page_floors":[{"source_page":"exact supplied reference","floor_label":'
        '"visible floor label or empty string","evidence_note":"short visible clue",'
        '"uncertainty_status":"uncertain or not_uncertain"}]}. Include one '
        "page_floors entry for each attached page. Use an empty observations array "
        "if no measurements are legible. Include "
        "uncertain observations but mark them uncertain. The approved source-page "
        "references, in attachment order, are:\n"
        + "\n".join(source_references)
    )

    try:
        from copilot import CopilotClient
    except ImportError as error:
        requirements_path = Path(__file__).resolve().parents[1] / "requirements.txt"
        raise PlanAnalysisError(
            "The GitHub Copilot SDK could not be imported by this Python interpreter "
            f"({sys.executable}). Install the application requirements for this "
            f"interpreter with:\n\"{sys.executable}\" -m pip install -r "
            f"\"{requirements_path}\"\nImport error: {error}"
        ) from error

    async def analyze():
        async with CopilotClient(mode="coding-agent") as client:
            auth_status = await client.get_auth_status()
            if not auth_status.is_authenticated:
                raise PlanAnalysisError(
                    "GitHub Copilot CLI is not signed in. Run `copilot login` "
                    "in a terminal, then restart the app and try again."
                )
            async with await client.create_session(
                model=model.strip(),
                tools={"available_tools": []},
            ) as session:
                return await session.send_and_wait(
                    prompt, attachments=attachments, timeout=timeout
                )

    try:
        response = asyncio.run(analyze())
    except PlanAnalysisError:
        raise
    except TimeoutError as error:
        raise PlanAnalysisError(
            "GitHub Copilot analysis timed out. Check the connection and try again."
        ) from error
    except Exception as error:
        auth_error = (
            "Session was not created with authentication info or custom provider"
        )
        if auth_error in str(error):
            raise PlanAnalysisError(
                "GitHub Copilot could not authenticate the analysis session. "
                "Run `copilot login` in a terminal, restart the app, and try again."
            ) from error
        raise PlanAnalysisError(
            f"GitHub Copilot request failed. Check Copilot sign-in and network access: {error}"
        ) from error

    response_text = getattr(getattr(response, "data", None), "content", None)
    if not isinstance(response_text, str) or not response_text.strip():
        raise PlanAnalysisError(
            "GitHub Copilot returned no readable extraction response."
        )
    return _decode_candidates(response_text, pages)
