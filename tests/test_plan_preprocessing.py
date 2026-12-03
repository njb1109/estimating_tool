import tempfile
import unittest
from pathlib import Path

import pymupdf
from PIL import Image

from estimating_tool.plan_preprocessing import prepare_plan_pages


class PreparePlanPagesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.output_dir = self.root / "prepared"

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_pdf_pages_are_rendered_in_source_order(self) -> None:
        pdf_path = self.root / "plans.pdf"
        document = pymupdf.open()
        document.new_page(width=72, height=72)
        document.new_page(width=144, height=72)
        document.save(pdf_path)
        document.close()

        result = prepare_plan_pages([pdf_path], self.output_dir)

        self.assertEqual([page.source_page for page in result.pages], [1, 2])
        self.assertEqual(result.failures, ())
        self.assertGreater(result.pages[0].width, 0)
        self.assertGreater(result.pages[1].width, result.pages[0].width)
        self.assertTrue(all(page.image_path.is_file() for page in result.pages))

    def test_large_pdf_page_is_rendered_at_model_input_resolution(self) -> None:
        pdf_path = self.root / "large_plan.pdf"
        document = pymupdf.open()
        document.new_page(width=36 * 72, height=24 * 72)
        document.save(pdf_path)
        document.close()

        result = prepare_plan_pages([pdf_path], self.output_dir)

        self.assertEqual(len(result.pages), 1)
        page = result.pages[0]
        self.assertEqual((page.width, page.height), (1536, 1024))
        self.assertEqual(result.failures, ())

    def test_image_order_is_preserved_and_images_are_normalized(self) -> None:
        first = self.root / "first.jpg"
        second = self.root / "second.png"
        Image.new("L", (20, 10), color=128).save(first)
        Image.new("RGBA", (30, 10), color=(1, 2, 3, 255)).save(second)

        result = prepare_plan_pages([second, first], self.output_dir)

        self.assertEqual(
            [page.source_path for page in result.pages],
            [second, first],
        )
        self.assertEqual([page.source_page for page in result.pages], [1, 1])
        self.assertEqual([(page.width, page.height) for page in result.pages], [(30, 10), (20, 10)])
        self.assertTrue(all(page.image_path.suffix == ".png" for page in result.pages))
        self.assertEqual(result.failures, ())

    def test_large_images_are_downsized_before_being_saved(self) -> None:
        source = self.root / "large.png"
        Image.new("RGB", (3000, 1000), color="white").save(source)

        result = prepare_plan_pages([source], self.output_dir)

        self.assertEqual(len(result.pages), 1)
        page = result.pages[0]
        self.assertEqual((page.width, page.height), (1536, 512))
        self.assertEqual(result.failures, ())

    def test_unsupported_and_corrupt_files_are_reported_without_losing_valid_pages(self) -> None:
        valid_image = self.root / "valid.png"
        corrupt_image = self.root / "corrupt.jpg"
        unsupported = self.root / "notes.txt"
        Image.new("RGB", (8, 8), color="white").save(valid_image)
        corrupt_image.write_bytes(b"not an image")
        unsupported.write_text("not a plan", encoding="utf-8")

        result = prepare_plan_pages(
            [unsupported, valid_image, corrupt_image],
            self.output_dir,
        )

        self.assertEqual([page.source_path for page in result.pages], [valid_image])
        self.assertEqual(len(result.failures), 2)
        self.assertIn("Unsupported file type", result.failures[0].message)
        self.assertIn("Could not read image", result.failures[1].message)
        self.assertTrue(result.pages[0].image_path.is_file())

    def test_corrupt_pdf_is_reported_as_a_file_failure(self) -> None:
        corrupt_pdf = self.root / "corrupt.pdf"
        corrupt_pdf.write_bytes(b"not a PDF")

        result = prepare_plan_pages([corrupt_pdf], self.output_dir)

        self.assertEqual(result.pages, ())
        self.assertEqual(len(result.failures), 1)
        self.assertIsNone(result.failures[0].source_page)
        self.assertIn("Could not read PDF", result.failures[0].message)


if __name__ == "__main__":
    unittest.main()
