"""Prepare selected plan pages as local images for a user-controlled handoff."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Sequence
from uuid import uuid4

import pymupdf
from PIL import Image, ImageOps, UnidentifiedImageError


_PDF_SUFFIX = ".pdf"
_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg"}
_PDF_RENDER_DPI = 200
MAX_PREPARED_IMAGE_SIDE = 1536


@dataclass(frozen=True)
class PreparedPage:
    """A normalized page image and its location in the source plan set."""

    source_path: Path
    source_page: int
    image_path: Path
    width: int
    height: int


@dataclass(frozen=True)
class PageFailure:
    """A source file or page that could not be prepared."""

    source_path: Path
    source_page: int | None
    message: str


@dataclass(frozen=True)
class PreprocessingResult:
    """Prepared plan pages and explicit failures, in source order."""

    pages: tuple[PreparedPage, ...]
    failures: tuple[PageFailure, ...]


def prepare_plan_pages(
    sources: Sequence[Path],
    output_dir: Path,
) -> PreprocessingResult:
    """Render PDFs and normalize ordered PNG/JPEG inputs to local PNG pages.

    The order of ``sources`` is preserved; pages within each PDF retain their
    document order. Image callers can arrange their paths before calling this
    function. PDF page numbers are one-based; each image is one source page.
    The resulting images stay local until the estimator manually uploads them.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    pages: list[PreparedPage] = []
    failures: list[PageFailure] = []

    for source in sources:
        suffix = source.suffix.lower()
        if suffix == _PDF_SUFFIX:
            _prepare_pdf(source, output_dir, pages, failures)
        elif suffix in _IMAGE_SUFFIXES:
            _prepare_image(source, output_dir, pages, failures)
        else:
            failures.append(
                PageFailure(
                    source_path=source,
                    source_page=None,
                    message="Unsupported file type. Select a PDF, PNG, or JPEG plan.",
                )
            )

    return PreprocessingResult(tuple(pages), tuple(failures))


def _prepare_pdf(
    source: Path,
    output_dir: Path,
    pages: list[PreparedPage],
    failures: list[PageFailure],
) -> None:
    try:
        document = pymupdf.open(source)
    except (pymupdf.FileDataError, OSError, RuntimeError) as error:
        failures.append(_file_failure(source, f"Could not read PDF: {error}"))
        return

    with document:
        if document.is_encrypted:
            failures.append(_file_failure(source, "Password-protected PDFs are not supported."))
            return
        if document.page_count == 0:
            failures.append(_file_failure(source, "The PDF contains no pages."))
            return

        for page_index in range(document.page_count):
            page_number = page_index + 1
            try:
                page = document.load_page(page_index)
                scale = min(
                    _PDF_RENDER_DPI / 72,
                    MAX_PREPARED_IMAGE_SIDE / max(page.rect.width, page.rect.height),
                )
                pixmap = page.get_pixmap(
                    matrix=pymupdf.Matrix(scale, scale),
                    alpha=False,
                )
                output_path = _new_output_path(output_dir)
                pixmap.save(output_path)
                pages.append(
                    PreparedPage(
                        source_path=source,
                        source_page=page_number,
                        image_path=output_path,
                        width=pixmap.width,
                        height=pixmap.height,
                    )
                )
            except (pymupdf.FileDataError, OSError, RuntimeError, ValueError) as error:
                failures.append(
                    PageFailure(
                        source_path=source,
                        source_page=page_number,
                        message=f"Could not prepare PDF page {page_number}: {error}",
                    )
                )


def _prepare_image(
    source: Path,
    output_dir: Path,
    pages: list[PreparedPage],
    failures: list[PageFailure],
) -> None:
    try:
        with Image.open(source) as image:
            image.verify()
        with Image.open(source) as image:
            normalized = ImageOps.exif_transpose(image).convert("RGB")
            normalized.thumbnail(
                (MAX_PREPARED_IMAGE_SIDE, MAX_PREPARED_IMAGE_SIDE),
                Image.Resampling.LANCZOS,
            )
            output_path = _new_output_path(output_dir)
            normalized.save(output_path, format="PNG")
            pages.append(
                PreparedPage(
                    source_path=source,
                    source_page=1,
                    image_path=output_path,
                    width=normalized.width,
                    height=normalized.height,
                )
            )
    except (OSError, UnidentifiedImageError, ValueError) as error:
        failures.append(_file_failure(source, f"Could not read image: {error}"))


def _new_output_path(output_dir: Path) -> Path:
    return output_dir / f"{uuid4().hex}.png"


def _file_failure(source: Path, message: str) -> PageFailure:
    return PageFailure(source_path=source, source_page=None, message=message)
