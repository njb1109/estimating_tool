from pathlib import Path

from PySide6.QtGui import QImageReader
from PySide6.QtPdf import QPdfDocument


def get_plan_page_count(file_path):
    path = Path(file_path)
    if path.suffix.lower() == ".pdf":
        document = QPdfDocument(None)
        try:
            error = document.load(str(path))
            if error != QPdfDocument.Error.None_:
                raise ValueError(f"Unable to read PDF pages from {path.name}.")
            page_count = document.pageCount()
        finally:
            document.close()
        if page_count < 1:
            raise ValueError(f"No readable pages were found in {path.name}.")
        return page_count

    if path.suffix.lower() not in {".png", ".jpg", ".jpeg"}:
        raise ValueError(f"Unsupported plan file type: {path.suffix or 'unknown'}")
    reader = QImageReader(str(path))
    if not reader.canRead():
        raise ValueError(f"Unable to read image file {path.name}: {reader.errorString()}")
    page_count = reader.imageCount()
    return page_count if page_count > 0 else 1


def format_file_size(size_in_bytes):
    if size_in_bytes < 1024:
        return f"{size_in_bytes} bytes"
    if size_in_bytes < 1024 * 1024:
        value = size_in_bytes / 1024
        unit = "KB"
    else:
        value = size_in_bytes / (1024 * 1024)
        unit = "MB"
    return f"{value:.2f}".rstrip("0").rstrip(".") + f" {unit}"
