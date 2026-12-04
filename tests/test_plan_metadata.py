import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter, QPdfWriter
from PySide6.QtWidgets import QApplication

from estimating_tool.plan_metadata import format_file_size, get_plan_page_count


def test_page_count_for_pdf_and_raster_image(tmp_path):
    app = QApplication.instance() or QApplication([])
    pdf_path = tmp_path / "two-pages.pdf"
    writer = QPdfWriter(str(pdf_path))
    painter = QPainter(writer)
    painter.drawText(100, 100, "First page")
    writer.newPage()
    painter.drawText(100, 100, "Second page")
    painter.end()
    del painter
    del writer

    image_path = tmp_path / "one-page.png"
    image = QImage(20, 20, QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.white)
    assert image.save(str(image_path))

    assert get_plan_page_count(pdf_path) == 2
    assert get_plan_page_count(image_path) == 1


def test_file_size_labels_include_units():
    assert format_file_size(500) == "500 bytes"
    assert format_file_size(2048) == "2 KB"
