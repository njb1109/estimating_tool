import base64
import json
import math
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QSize, Qt
from PySide6.QtGui import QImageReader
from PySide6.QtPdf import QPdfDocument


DEFAULT_MODEL = "claude-haiku-5-5"
MAX_PREPARED_PAGE_DIMENSION = 2048
ANTHROPIC_MESSAGES_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_API_VERSION = "2023-06-01"
KEYRING_SERVICE = "CCE270.Estimator"
KEYRING_USERNAME = "anthropic-api-key"
SUPPORTED_UNITS = {
    "ft", "foot", "feet", "in", "inch", "inches", "ft²", "sq ft", "square feet",
    "ft³", "cu ft", "cubic feet", "yd³", "cu yd", "cubic yards", "lb", "lbs",
    "pound", "pounds", "bf", "board feet", "lf", "linear ft", "linear feet",
    "piece", "pieces", "sheet", "sheets",
}


class PlanAnalysisError(Exception):
    pass


class CredentialStoreError(PlanAnalysisError):
    pass


class _RejectRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, _request, _response, _code, _message, _headers, _url):
        return None


def _open_anthropic_request(request, timeout):
    opener = urllib.request.build_opener(_RejectRedirects())
    return opener.open(request, timeout=timeout)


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
        raise PlanAnalysisError("Claude returned a malformed response; no candidates were saved.") from error
    if not isinstance(payload, dict) or not isinstance(payload.get("observations"), list):
        raise PlanAnalysisError(
            "Claude returned an unsupported response shape; no candidates were saved."
        )

    page_by_reference = {page.source_reference: page for page in pages}
    candidates = []
    for observation in payload["observations"]:
        if not isinstance(observation, dict):
            raise PlanAnalysisError(
                "Claude returned an unsupported observation; no candidates were saved."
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
                "Claude returned an incomplete or unsupported observation; no candidates were saved."
            )
        if isinstance(value, float) and not math.isfinite(value):
            raise PlanAnalysisError(
                "Claude returned a non-finite measurement; no candidates were saved."
            )
        source_page = page_by_reference[source_reference]
        validation_error = (
            "" if _supported_unit(unit)
            else f"Unsupported or non-US customary unit: {unit}"
        )
        candidates.append({
            "source_plan_id": source_page.plan_id,
            "source_page": source_reference,
            "name": name.strip(),
            "value": str(value),
            "unit": unit.strip(),
            "evidence": evidence.strip(),
            "uncertainty_status": uncertainty,
            "validation_error": validation_error,
            "status": "unconfirmed",
        })
    return candidates


def request_claude_candidates(pages, api_key, model=DEFAULT_MODEL, timeout=60):
    if not pages:
        raise PlanAnalysisError("Select at least one prepared plan page.")
    if not api_key or not api_key.strip():
        raise CredentialStoreError("An Anthropic API key is not configured.")
    if not model or not model.strip():
        raise PlanAnalysisError("Enter an Anthropic Claude model name in local settings.")

    content = [{
        "type": "text",
        "text": (
            "Inspect only the visible text and measurements in each attached residential "
            "construction plan page. Do not infer hidden or missing dimensions, perform "
            "structural design, confirm any measurement, or calculate material quantities. "
            "Return only valid JSON with this shape: "
            '{"observations":[{"source_page":"exact supplied reference","name":"visible '
            'measurement or callout","value":"literal visible value","unit":"US customary '
            'unit or the printed unit","evidence_note":"brief visible evidence",'
            '"uncertainty_status":"uncertain or not_uncertain"}]}. '
            "Use an empty observations array if no measurements are legible. Include "
            "uncertain observations but mark them uncertain. Each image is preceded by its "
            "exact source-page reference."
        ),
    }]
    for page in pages:
        content.extend([
            {"type": "text", "text": page.source_reference},
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": page.media_type,
                    "data": page.image_base64,
                },
            },
        ])
    body = json.dumps({
        "model": model.strip(),
        "max_tokens": 4096,
        "messages": [{"role": "user", "content": content}],
    }).encode("utf-8")
    request = urllib.request.Request(
        ANTHROPIC_MESSAGES_URL,
        data=body,
        headers={
            "Content-Type": "application/json",
            "x-api-key": api_key.strip(),
            "anthropic-version": ANTHROPIC_API_VERSION,
        },
        method="POST",
    )
    try:
        with _open_anthropic_request(request, timeout) as response:
            result = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        if error.code in {401, 403}:
            raise CredentialStoreError(
                "Anthropic rejected the API key. Check local API settings."
            ) from error
        raise PlanAnalysisError(
            f"Anthropic request failed with HTTP status {error.code}."
        ) from error
    except (TimeoutError, urllib.error.URLError) as error:
        if isinstance(error, urllib.error.URLError) and isinstance(error.reason, TimeoutError):
            message = "Anthropic request timed out. Check the connection and try again."
        else:
            message = "Unable to connect to Anthropic. Check the network and try again."
        raise PlanAnalysisError(message) from error
    except OSError as error:
        raise PlanAnalysisError(
            "Unable to complete the Anthropic network request."
        ) from error
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise PlanAnalysisError(
            "Anthropic returned a malformed API response."
        ) from error

    blocks = result.get("content") if isinstance(result, dict) else None
    if not isinstance(blocks, list):
        raise PlanAnalysisError("Anthropic returned an unsupported API response.")
    text_blocks = [
        block["text"] for block in blocks
        if isinstance(block, dict) and block.get("type") == "text"
        and isinstance(block.get("text"), str)
    ]
    if not text_blocks:
        raise PlanAnalysisError("Anthropic returned no readable extraction response.")
    return _decode_candidates("\n".join(text_blocks), pages)


def _secure_keyring():
    try:
        import keyring
    except ImportError as error:
        raise CredentialStoreError(
            "Secure API-key storage is unavailable. Install the application requirements."
        ) from error
    try:
        backend = keyring.get_keyring()
        if backend.priority <= 0:
            raise CredentialStoreError(
                "No encrypted operating-system credential store is available. "
                "The API key was not saved."
            )
    except keyring.errors.KeyringError as error:
        raise CredentialStoreError(
            f"Unable to access the encrypted credential store: {error}"
        ) from error
    return keyring


def load_api_key():
    keyring = _secure_keyring()
    try:
        return keyring.get_password(KEYRING_SERVICE, KEYRING_USERNAME) or ""
    except keyring.errors.KeyringError as error:
        raise CredentialStoreError(
            f"Unable to read the encrypted API key: {error}"
        ) from error


def save_api_key(api_key):
    if not api_key or not api_key.strip():
        raise CredentialStoreError("Enter a non-empty Anthropic API key.")
    keyring = _secure_keyring()
    try:
        keyring.set_password(KEYRING_SERVICE, KEYRING_USERNAME, api_key.strip())
    except keyring.errors.KeyringError as error:
        raise CredentialStoreError(
            f"Unable to save the API key in the encrypted credential store: {error}"
        ) from error


def delete_api_key():
    keyring = _secure_keyring()
    try:
        keyring.delete_password(KEYRING_SERVICE, KEYRING_USERNAME)
    except keyring.errors.PasswordDeleteError:
        return
    except keyring.errors.KeyringError as error:
        raise CredentialStoreError(
            f"Unable to remove the API key from the encrypted credential store: {error}"
        ) from error
