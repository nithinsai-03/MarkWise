from decimal import Decimal
from unittest import TestCase
from uuid import uuid4

from app.class_grading import MarkUpdate, Rule, Scan, evaluate, group_scans, reviewed_mark, rubric_suggestions, totals
from app.models import Page, Upload


def scan(number, *lines, barcode=(), flagged=False):
    upload = Upload(id=uuid4())
    page = Page(number=number, attempt=1, barcodes=list(barcode), flags=["Low OCR signal"] if flagged else [])
    page.regions = [{"text": line, "bbox": [0.1, top, 0.7, 0.02]} for line, top in lines]
    return Scan(upload, page)


class ClassGradingTests(TestCase):
    def test_groups_shuffled_pages_by_number_and_keeps_leading_zeros(self):
        a_main = scan(2, barcode=["00421"])
        b_main = scan(4, barcode=["00422"])
        a_third = scan(1, ("Student ID: 00421", 0.07), ("Page 3", 0.1))
        a_second = scan(6, ("Barcode number", 0.05), ("00421", 0.07), ("Page 2", 0.1))
        b_second = scan(3, ("00422", 0.08))
        groups, issues = group_scans([a_third, a_main, b_second, b_main, a_second], {})
        self.assertEqual(groups, {"00421": [a_main, a_second, a_third], "00422": [b_main, b_second]})
        self.assertEqual(issues, {})

    def test_keeps_duplicate_and_conflicting_ids_out_of_groups_until_reviewed(self):
        original = scan(1, barcode=["00421"])
        duplicate = scan(2, barcode=["00421"])
        ambiguous = scan(3, ("Student ID: 00421", 0.08), ("Student ID: 00422", 0.1))
        orphan = scan(4, ("Student ID: 00421", 0.08))
        footer = scan(5, ("Student ID: 00421", 0.7))
        scans = [original, duplicate, ambiguous, orphan, footer]
        groups, issues = group_scans(scans, {})
        self.assertEqual(groups, {})
        self.assertEqual(set(issues), {item.key for item in scans})
        groups, issues = group_scans(scans, {duplicate.key: {"student_id": "00422", "role": "main"}})
        self.assertEqual(groups, {"00421": [original, orphan], "00422": [duplicate]})
        self.assertEqual(set(issues), {ambiguous.key, footer.key})

    def test_imported_rules_draft_only_clear_objective_matches(self):
        suggestions = rubric_suggestions(
            "Q1. Choose a process\nQ2. Name the pigment\nQ3. Explain your answer",
            "Q1 | mcq | 1 | B\nQ2 | exact | 1 | chlorophyll; chlorophyll a\n"
            "Q3 | rubric | 2 | 1: Names the process; 1: Explains the role of light\nQ4 | mcq | 1 | Yes",
        )
        rules = [Rule.model_validate(item) for item in suggestions]
        self.assertEqual([item.id for item in rules], ["Q1", "Q2", "Q3"])
        self.assertEqual(rules[1].prompt, "Name the pigment")
        papers = [scan(1, ("Q1. (B)", 0.3), ("Q2. Chlorophyll a.", 0.4)),
                  scan(2, ("Q3. Plants use light", 0.3), ("to make sugars", 0.4))]
        results = evaluate(rules, papers, {})
        self.assertEqual([item["status"] for item in results], ["suggested", "suggested", "pending"])
        self.assertEqual(totals(results), {"allocated": "2", "maximum": "4", "pending": 1, "suggested": 2})
        uncertain = evaluate(rules, [scan(1, ("Q1. B", 0.3), flagged=True),
                                     scan(2, ("Q2. Starch", 0.3))], {})
        self.assertTrue(all(item["status"] == "pending" for item in uncertain))

    def test_review_can_award_zero_or_validated_partial_marks(self):
        rule = Rule(id="Q1", kind="mcq", marks=1, accepted=["B"])
        rubric = Rule(id="Q2", kind="rubric", marks=2, criteria=[
            {"label": "Names the process", "marks": 1}, {"label": "Explains the role of light", "marks": 1},
        ])
        source = "class:" + ("0" * 64)
        self.assertEqual(reviewed_mark(rule, MarkUpdate(source=source, question_id="Q1", revision=0,
                                                       status="reviewed", answer="C")), Decimal(0))
        review = MarkUpdate(source=source, question_id="Q2", revision=0, status="reviewed",
                            criterion_marks=[Decimal("0.5"), Decimal("1")])
        self.assertEqual(reviewed_mark(rubric, review), Decimal("1.5"))
        with self.assertRaisesRegex(ValueError, "within the limit"):
            reviewed_mark(rubric, review.model_copy(update={"criterion_marks": [Decimal("1.5"), Decimal("0.5")]}))
