from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

import pymupdf
from PIL import Image, ImageDraw

from app.annotated_report import question_pages
from app.class_grading import Rule, evaluate, rubric_suggestions
from app.cloud_ocr import GoogleVisionOCR
from app.documents import enhance, page_perspective
from app.ocr import OCRResult, Region
from app.worker import recognize_page
from test_class_grading import scan


class AssociationTests(TestCase):
    def setUp(self):
        self.rule = Rule(id="Q3(b)", kind="rubric", marks=2, criteria=[
            {"label": "Cooling", "keywords": ["cools"], "marks": 1},
            {"label": "Condensation", "keywords": ["forms droplets"], "marks": 1},
        ])

    def test_continued_answer_grades_both_points_and_exports_both_scans(self):
        first = scan(1, ("Q3(b). The vapour cools", .87))
        second = scan(2, ("Student ID: 007", .03), ("Page 2", .08), ("and forms droplets.", .22),
                      ("Q4. Next answer.", .39))
        answer, = evaluate([self.rule], [first, second], {})
        self.assertEqual((answer["status"], answer["mark"]), ("automatic", "2"))
        self.assertEqual(answer["answer"], "The vapour cools and forms droplets.")
        self.assertEqual([r["page_key"] for r in answer["candidates"]], [first.key, second.key])
        with TemporaryDirectory() as folder, pymupdf.open() as pdf:
            image = Path(folder) / "source.png"
            Image.new("RGB", (400, 600), "white").save(image)
            with patch("app.annotated_report.source_image", return_value=image):
                question_pages(pdf, answer, [first, second])
            self.assertEqual(len(pdf), 2)
            self.assertIn("Booklet page 2", pdf[1].get_text())

    def test_guide_resolves_nested_parts_and_explicit_continuations(self):
        rows = rubric_suggestions("Q3. Explain\n(b) Describe condensation",
                                  "Q3(b) | rubric | 1 | 1: Result => forms droplets")
        self.assertEqual(rows[0]["prompt"], "Describe condensation")
        first = scan(1, ("Q3.", .30), ("(b) The vapour cools.", .40))
        second = scan(2, ("Q3(b) (continued)", .20), ("It forms droplets.", .25))
        item, = evaluate([self.rule], [first, second], {})
        self.assertEqual((item["mark"], item["answer"]), ("2", "The vapour cools. It forms droplets."))

    def test_ambiguous_page_break_does_not_attach_a_second_answer(self):
        first = scan(1, ("Q3(b) It cools.", .45))
        second = scan(2, ("Something forms droplets.", .26), ("Q4. More", .4))
        answer, = evaluate([self.rule], [first, second], {})
        self.assertEqual(answer["answer"], "It cools.")
        self.assertTrue(answer["candidates"][0]["possible_continuation"])
        self.assertEqual(answer["criterion_marks"], ["1", None])


class PageRecognitionTests(TestCase):
    def test_corrected_photo_evidence_maps_to_original(self):
        image = Image.new("RGB", (600, 800), "#222222")
        ImageDraw.Draw(image).polygon([(80, 40), (560, 100), (540, 750), (35, 710)], fill="white")
        self.assertIsNotNone(page_perspective(image))
        self.assertIsNone(page_perspective(Image.new("RGB", image.size, "white")))
        provider = Mock()
        provider.extract.return_value = OCRResult(provider="test", cost_inr=0, regions=[
            Region(text="Q1", bbox=(0, 0, .1, .05), confidence=1)])
        with TemporaryDirectory() as folder:
            prepared, _ = enhance(image)
            path = Path(folder) / "enhanced.png"
            result = recognize_page(provider, path, prepared, image, "image/jpeg")
            self.assertFalse(provider.extract.call_args.args[0].exists())
            x, y, _, _ = result.regions[0].bbox
            self.assertAlmostEqual(x, 80 / 600, delta=.02)
            self.assertAlmostEqual(y, 40 / 800, delta=.02)

    @patch("app.cloud_ocr.requests.post")
    def test_cloud_response_keeps_line_breaks_and_coordinates(self, post):
        def word(value, line):
            return {"symbols": [{"text": value, "property": {"detectedBreak": {"type": "LINE_BREAK"}}}],
                    "boundingBox": {"vertices": [{"x": 2, "y": line}, {"x": 80, "y": line + 8}]},
                    "confidence": .98}
        annotation = {"pages": [{"width": 100, "height": 100, "blocks": [{"paragraphs": [
            {"words": [word("Q1", 10), word("Water", 20)]}]}]}]}
        post.return_value.json.return_value = {"responses": [{"fullTextAnnotation": annotation}]}
        with TemporaryDirectory() as folder:
            path = Path(folder) / "page.png"
            Image.new("L", (100, 100), "white").save(path)
            result = GoogleVisionOCR("test").extract(path)
        self.assertEqual([line.text for line in result.regions], ["Q1", "Water"])
        self.assertAlmostEqual(result.regions[0].bbox[1], .1)
