"""Validate imported plan files before storing them in a project."""

from __future__ import annotations

from pathlib import Path

import pymupdf
from PIL import Image, UnidentifiedImageError


_PDF_SUFFIX = ".pdf"
_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg"}


class PlanValidationError(ValueError):
    """Raised when an imported plan is unsupported or unreadable."""


def validate_plan_file(source: Path) -> None:
    """Check that a PDF or PNG/JPEG is readable without modifying the source."""
    suffix = source.suffix.lower()
    if suffix == _PDF_SUFFIX:
        _validate_pdf(source)
    elif suffix in _IMAGE_SUFFIXES:
        _validate_image(source)
    else:
        raise PlanValidationError(
            "Unsupported file type. Select a PDF, PNG, or JPEG plan."
        )


def _validate_pdf(source: Path) -> None:
    try:
        document = pymupdf.open(source)
    except (pymupdf.FileDataError, OSError, RuntimeError, ValueError) as error:
        raise PlanValidationError(f"Could not read PDF: {error}") from error

    with document:
        if document.is_encrypted:
            raise PlanValidationError("Password-protected PDFs are not supported.")
        if document.page_count == 0:
            raise PlanValidationError("The PDF contains no pages.")


def _validate_image(source: Path) -> None:
    try:
        with Image.open(source) as image:
            image.verify()
    except (OSError, UnidentifiedImageError, ValueError) as error:
        raise PlanValidationError(f"Could not read image: {error}") from error
