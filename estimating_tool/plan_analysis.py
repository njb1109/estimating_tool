import asyncio
import base64
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QSize, Qt
from PySide6.QtGui import QImageReader
from PySide6.QtPdf import QPdfDocument


DEFAULT_MODEL = "auto"
MAX_PREPARED_PAGE_DIMENSION = 2048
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


SUPPORTED_ESTIMATE_GROUPS = {
    "Concrete",
    "Wood framing",
    "Sheathing/board materials",
}


def _format_quantity(value, unit):
    if value is None:
        return "Incomplete"
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PlanAnalysisError(
            "Copilot returned a non-numeric estimate quantity; no estimate was saved."
        )
    if not math.isfinite(value) or value < 0:
        raise PlanAnalysisError(
            "Copilot returned an invalid estimate quantity; no estimate was saved."
        )
    formatted = f"{value:.2f}".rstrip("0").rstrip(".")
    return f"{formatted} {unit}"


def _decode_estimate(response_text, pages):
    try:
        payload = json.loads(response_text)
    except json.JSONDecodeError as error:
        raise PlanAnalysisError(
            "Copilot returned a malformed estimate; no results were saved."
        ) from error
    if (
        not isinstance(payload, dict)
        or not isinstance(payload.get("items"), list)
        or not isinstance(payload.get("clarifications"), list)
        or (not payload["items"] and not payload["clarifications"])
    ):
        raise PlanAnalysisError(
            "Copilot returned an unsupported estimate response; no results were saved."
        )

    approved_pages = {page.source_reference for page in pages}
    items = []
    for item in payload["items"]:
        if not isinstance(item, dict):
            raise PlanAnalysisError(
                "Copilot returned an unsupported estimate line; no results were saved."
            )
        group = item.get("group")
        name = item.get("item")
        unit = item.get("unit")
        base_quantity = item.get("base_quantity")
        final_quantity = item.get("final_quantity")
        waste_factor = item.get("waste_factor")
        source_pages = item.get("source_pages")
        assumptions = item.get("assumptions")
        clarification = item.get("clarification", "")
        if (
            not isinstance(group, str) or group not in SUPPORTED_ESTIMATE_GROUPS
            or not isinstance(name, str) or not name.strip()
            or not isinstance(unit, str) or unit.strip().lower() not in SUPPORTED_UNITS
            or not isinstance(source_pages, list) or not source_pages
            or any(
                not isinstance(reference, str) or reference not in approved_pages
                for reference in source_pages
            )
            or not isinstance(assumptions, str) or not assumptions.strip()
            or not isinstance(clarification, str)
        ):
            raise PlanAnalysisError(
                "Copilot returned an incomplete estimate line, unsupported unit, "
                "or unapproved source-page reference; no results were saved."
            )
        expected_waste = 3 if group == "Concrete" else 5
        try:
            waste_percent = float(str(waste_factor).rstrip("%").strip())
        except (TypeError, ValueError) as error:
            raise PlanAnalysisError(
                "Copilot returned an invalid waste factor; no results were saved."
            ) from error
        if waste_percent != expected_waste:
            raise PlanAnalysisError(
                f"Copilot returned {waste_percent:g}% waste for {group}; "
                f"the required factor is {expected_waste}%."
            )
        if (base_quantity is None) != (final_quantity is None):
            raise PlanAnalysisError(
                "Copilot returned only one of the base/final quantities; "
                "no results were saved."
            )
        complete = base_quantity is not None and not clarification.strip()
        base_label = _format_quantity(base_quantity, unit) if complete else "Incomplete"
        final_label = _format_quantity(final_quantity, unit) if complete else "Incomplete"
        items.append({
            "group": group,
            "item": name.strip(),
            "base_quantity": base_label,
            "waste_factor": f"{expected_waste}%",
            "final_quantity": final_label,
            "unit": unit.strip(),
            "source_page": "; ".join(source_pages),
            "assumptions": assumptions.strip(),
            "reviewed": False,
            "complete": complete,
            "review_status": "Needs review" if complete else "Needs clarification",
            "clarification": clarification.strip(),
        })
        if not complete and not clarification.strip():
            raise PlanAnalysisError(
                "An incomplete estimate line must include a clarification question."
            )

    clarifications = payload["clarifications"]
    if any(not isinstance(question, str) or not question.strip()
           for question in clarifications):
        raise PlanAnalysisError(
            "Copilot returned an invalid clarification; no results were saved."
        )
    clean_clarifications = [question.strip() for question in clarifications]
    for item in items:
        question = item["clarification"]
        if question and question not in clean_clarifications:
            clean_clarifications.append(question)
    return {"items": items, "clarifications": clean_clarifications}


def request_copilot_estimate(pages, model=DEFAULT_MODEL, timeout=60):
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
        "You are preparing a draft structural-material quantity estimate for a "
        "residential construction estimator. Analyze only the attached, approved "
        "plan pages. Return quantities for concrete, wood framing (including board "
        "feet), and sheathing/board materials. Do not estimate prices, design or "
        "approve structural elements, or claim code compliance. Never invent or "
        "assume a missing, conflicting, illegible, or uncertain dimension. Omit "
        "unsupported quantities and ask a concise question in clarifications; "
        "incomplete line items must use null for both quantities and include a "
        "clarification question.\n"
        "Use only these units (one unit per line; make separate lines for a material "
        "reported in multiple units): ft, in, ft², ft³, yd³, lb, board feet, linear "
        "feet, pieces, sheets. Every line must include its group, item, numeric "
        "base_quantity and final_quantity (or null for both if incomplete), unit, "
        "source_pages (exact references "
        "from the approved list), and a concise assumptions string with formulas "
        "and plan callouts. Use a 3% waste factor for concrete and 5% for wood "
        "framing and sheathing/board materials, applying it exactly once. Round "
        "fractional base counts of pieces/sheets up before waste and round the "
        "final counts up again. Keep continuous quantities precise and display no "
        "more than two decimals. Clearly distinguish base quantities from final "
        "quantities.\n"
        "Apply these takeoff formulas only when the required dimensions and "
        "callouts are visible and unambiguous:\n"
        "- Concrete: slab, footing, or wall volume = length × width × thickness; "
        "rectangular column = length × width × height; round column = π × "
        "(diameter ÷ 2)² × height; triangular section = 0.5 × base × height × "
        "length. Convert inches to feet by dividing by 12, and ft³ to yd³ by "
        "dividing by 27. Sum supported shapes before applying waste; subtract "
        "large openings only when their dimensions are shown. Approximate stair "
        "volume as the sum of 0.5 × run × rise × width for each shown step plus "
        "the landing slab.\n"
        "- Wood: board feet = (nominal thickness in × nominal width in × length "
        "in ft) ÷ 12. Stud count = ceil(wall length in ft × 12 ÷ spacing in in + "
        "1); add corner, intersection, and opening framing only when shown or "
        "fully specified. Three plate runs (one bottom and two top) = 3 × wall "
        "length in linear feet. Floor joists = ceil(building length in ft × 12 ÷ "
        "spacing in in + 1). Do not infer header sizes or unspecified opening "
        "framing. Rafter count = (ridge length in ft × 12 ÷ spacing in in + 1) "
        "× 2 sides; calculate rafter length from horizontal run and the shown "
        "pitch factor, then include shown overhang. For trusses, use one per "
        "shown spacing interval plus one end truss.\n"
        "- Sheathing/boards: wall area = confirmed exterior perimeter × wall "
        "height, less only large openings with visible dimensions; add a gable "
        "triangle as 0.5 × base × height when present. Roof plan dimensions "
        "include the shown overhangs; roof surface area = adjusted plan area × "
        "pitch factor (4/12: 1.054; 6/12: 1.118; 8/12: 1.202; 12/12: 1.414). "
        "Floor area = confirmed length × width, less shown large openings. Use "
        "32 ft² per 4 × 8 ft sheet unless another sheet size is specified. Base "
        "sheets = ceil(surface area ÷ sheet coverage).\n"
        "Show the formula, plan dimensions/callouts, conversions, and rounding "
        "order in assumptions. Do not invent dimensions, spacing, openings, "
        "pitch, sheet size, or framing details; ask a clarification instead.\n"
        "Return only valid JSON with this shape: "
        '{"items":[{"group":"Concrete, Wood framing, or Sheathing/board materials",'
        '"item":"material or assembly","base_quantity":0,"waste_factor":"3% or 5%",'
        '"final_quantity":0,"unit":"one supported unit","source_pages":'
        '["exact supplied reference"],"assumptions":"formula, dimensions, and '
        'visible clues","clarification":""}],"clarifications":["question"]}. '
        "Use empty items and list the missing information in clarifications if no "
        "quantity can be supported. The approved source-page references, in "
        "attachment order, are:\n" + "\n".join(source_references)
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
    return _decode_estimate(response_text, pages)
