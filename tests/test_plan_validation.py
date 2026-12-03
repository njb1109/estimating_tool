import tempfile
import unittest
from pathlib import Path

import pymupdf
from PIL import Image

from estimating_tool.plan_validation import PlanValidationError, validate_plan_file


class PlanValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_accepts_readable_pdf_and_images(self) -> None:
        pdf_path = self.root / "plans.pdf"
        document = pymupdf.open()
        document.new_page()
        document.save(pdf_path)
        document.close()
        image_path = self.root / "plan.png"
        Image.new("RGB", (20, 10), color="white").save(image_path)

        validate_plan_file(pdf_path)
        validate_plan_file(image_path)

    def test_rejects_corrupt_and_unsupported_files(self) -> None:
        corrupt_pdf = self.root / "corrupt.pdf"
        corrupt_pdf.write_bytes(b"not a PDF")
        corrupt_image = self.root / "corrupt.jpg"
        corrupt_image.write_bytes(b"not an image")
        unsupported = self.root / "notes.txt"
        unsupported.write_text("not a plan", encoding="utf-8")

        with self.assertRaisesRegex(PlanValidationError, "Could not read PDF"):
            validate_plan_file(corrupt_pdf)
        with self.assertRaisesRegex(PlanValidationError, "Could not read image"):
            validate_plan_file(corrupt_image)
        with self.assertRaisesRegex(PlanValidationError, "Unsupported file type"):
            validate_plan_file(unsupported)

    def test_rejects_empty_pdf(self) -> None:
        pdf_path = self.root / "empty.pdf"
        content = bytearray(b"%PDF-1.4\n")
        object_offsets = [0]
        for object_number, body in enumerate(
            (
                b"<< /Type /Catalog /Pages 2 0 R >>",
                b"<< /Type /Pages /Kids [] /Count 0 >>",
            ),
            start=1,
        ):
            object_offsets.append(len(content))
            content.extend(f"{object_number} 0 obj\n".encode("ascii"))
            content.extend(body)
            content.extend(b"\nendobj\n")
        xref_offset = len(content)
        content.extend(b"xref\n0 3\n0000000000 65535 f \n")
        for offset in object_offsets[1:]:
            content.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
        content.extend(
            (
                b"trailer\n<< /Size 3 /Root 1 0 R >>\nstartxref\n"
                + f"{xref_offset}\n".encode("ascii")
                + b"%%EOF\n"
            )
        )
        pdf_path.write_bytes(content)

        with self.assertRaisesRegex(PlanValidationError, "contains no pages"):
            validate_plan_file(pdf_path)


if __name__ == "__main__":
    unittest.main()
