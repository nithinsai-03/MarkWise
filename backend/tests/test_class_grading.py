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
    def test_import_keeps_wrapped_questions_and_subparts(self):
        suggestions = rubric_suggestions(
            "Section A\n1. Explain how sound moves\nthrough air.\n"
            "(b) Explain why it needs a medium.\nAll the best!\n1/1",
            "Q1 | rubric | 1 | 1: Names compressions and rarefactions",
        )
        self.assertEqual(suggestions[0]["prompt"],
                         "Explain how sound moves through air. (b) Explain why it needs a medium.")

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
        self.assertEqual([item["status"] for item in results], ["automatic", "automatic", "pending"])
        self.assertEqual(totals(results), {"allocated": "2", "maximum": "4", "graded": "2", "automatic": 2, "partial_automatic": 0, "pending": 1, "suggested": 0})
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


class AdmissionGroupingTests(TestCase):
    def test_admission_only_headers_combined_and_split(self):
        first = scan(4, ("Admission No. AB-001   Name: Riya Shah   Page 1 of 2", .04))
        second = scan(1, ("Adm No.", .04), ("AB-001", .06), ("Student Name:", .08),
                      ("RIYA SHAH", .09), ("Page 2 of 2", .10))
        self.assertEqual(group_scans([second, first], {}), ({"AB-001": [first, second]}, {}))

    def test_repeated_student_barcode_on_thirty_five_shuffled_pages(self):
        expected = {}
        for i in range(20):
            number = f"{901+i:05}"
            count = 1 if i in {0, 6, 9, 10, 13} else 2
            expected[number] = [scan(n, (f"Student ID: {number}", .04), (f"Page {n}", .07),
                                     barcode=[number]) for n in range(1, count+1)]
        pages = [p for booklet in expected.values() for p in booklet]
        self.assertEqual(len(pages), 35)
        self.assertEqual(group_scans(list(reversed(pages)), {}), (expected, {}))

    def test_names_are_checked_within_each_admission_number(self):
        first = scan(1, ("Admission No: 001", .03), ("Name: Anu", .06), ("Page 1", .09))
        extra = scan(2, ("Admission No: 001", .03), ("Name: Ani", .06), ("Page 2", .09))
        other = scan(1, ("Admission No: 002", .03), ("Name: Anu", .06), ("Page 1", .09))
        groups, issues = group_scans([first, extra, other], {})
        self.assertEqual(groups, {"002": [other]})
        self.assertEqual(set(issues), {first.key, extra.key})
        decision = {extra.key: {"student_id": "001", "student_name": "Anu", "role": "additional", "page_number": 2}}
        self.assertEqual(group_scans([extra, first], decision), ({"001": [first, extra]}, {}))

    def test_duplicate_page_gap_and_conflicting_identity(self):
        first = scan(1, ("Admission No: 001", .03), ("Page 1 of 2", .07))
        second = scan(1, ("Admission No: 001", .03), ("Page 2 of 2", .07))
        duplicate = scan(3, ("Admission No: 001", .03), ("Page 2 of 2", .07))
        bad_id = scan(4, ("Admission No: 001", .03), barcode=["002"])
        for papers in [[first], [second], [first, second, duplicate], [bad_id]]:
            groups, issues = group_scans(papers, {})
            self.assertFalse(groups)
            self.assertEqual(set(issues), {s.key for s in papers})
        groups, issues = group_scans([duplicate, second, first], {duplicate.key: {"excluded": True}})
        self.assertEqual((groups, issues), ({"001": [first, second]}, {}))

    def test_low_confidence_identity_requires_review(self):
        first = scan(1, ("Admission No: 001", .03))
        first.page.regions[0]["confidence"] = .45
        groups, issues = group_scans([first], {})
        self.assertFalse(groups)
        self.assertIn(first.key, issues)


class KeywordGradingTests(TestCase):
    def setUp(self):
        guide = """Q1 / Plant cells
Award 1 mark for: plant cells have chloroplasts; animal cells do not.
Award 1 mark for: draw a labelled diagram.

Q1 | rubric | 2 | 1: Chloroplast difference; 1: Labelled
diagram
"""
        data = rubric_suggestions("Q1. Describe a plant cell.", guide)
        self.rule = Rule.model_validate(data[0])
        self.paper = scan(1, ("Q1. Plant cells have chloroplasts.", .35),
                          ("Animal cells do not.", .39))

    def test_imported_teacher_wording_awards_partial_credit_with_reason(self):
        self.assertEqual(len(self.rule.criteria), 2)
        result = evaluate([self.rule], [self.paper], {})[0]
        self.assertEqual((result["mark"], result["status"]), ("1", "suggested"))
        self.assertEqual(result["criterion_marks"], ["1", None])
        self.assertIn("chloroplasts", result["criterion_reasons"][0]["detail"])
        self.assertIn("original sheet", result["criterion_reasons"][1]["detail"])

    def test_negation_and_unreliable_scans_do_not_earn_keyword_credit(self):
        opposite = scan(1, ("Q1. Plant cells have no chloroplasts. Animal cells do.", .3))
        noisy = scan(1, ("Q1. Plant cells have chloroplasts. Animal cells do not.", .3), flagged=True)
        for paper in (opposite, noisy):
            result = evaluate([self.rule], [paper], {})[0]
            self.assertEqual(result["status"], "pending")
            self.assertIsNone(result["mark"])

    def test_pending_decision_keeps_keyword_feedback_without_adding_marks(self):
        decision = {"status": "pending", "page_key": self.paper.key, "region": 0, "answer": "",
                    "mark": None, "criterion_marks": []}
        result = evaluate([self.rule], [self.paper], {"Q1": decision})[0]
        self.assertIsNone(result["mark"])
        self.assertEqual(result["keyword_mark"], "1")
        self.assertEqual(result["criterion_marks"], ["1", None])

    def test_explicit_phrases_require_whole_words(self):
        rule = Rule.model_validate(rubric_suggestions("", "Q1 | rubric | 1 | 1: Unit => 180 J | 180 joules")[0])
        for response, credit in [("180 joules", "1"), ("180 J", "1"), ("1180 J", None), ("180 kg", None)]:
            result = evaluate([rule], [scan(1, ("Q1. " + response, .4))], {})[0]
            self.assertEqual(result["mark"], credit)

    def test_written_answer_is_graded_when_every_criterion_matches(self):
        rule = Rule.model_validate(rubric_suggestions(
            "", "Q1 | rubric | 2 | 1: First difference => cell wall; 1: Second difference => large vacuole",
        )[0])
        record = [scan(1, ("Q1. Plant cells have a cell wall and a large vacuole.", .3))]
        answer = evaluate([rule], record, {})[0]
        self.assertEqual((answer["mark"], answer["status"]), ("2", "automatic"))
        self.assertEqual(answer["criterion_marks"], ["1", "1"])
        self.assertIn("large vacuole", answer["criterion_reasons"][1]["detail"])
        record[0].page.regions[0]["confidence"] = .83
        answer = evaluate([rule], record, {})[0]
        self.assertEqual(answer["status"], "suggested")
        self.assertEqual(totals([answer])["graded"], "0")

    def test_clear_incorrect_choice_counts_zero_but_ambiguous_choice_goes_to_review(self):
        rule = Rule(id="Q1", marks=1, kind="mcq", accepted=["B"])
        paper = scan(1, ("Q1. C", .3))
        answer = evaluate([rule], [paper], {})[0]
        self.assertEqual((answer["mark"], answer["status"]), ("0", "automatic"))
        self.assertIn("accepts B", answer["reason"])
        paper.page.regions[0]["confidence"] = .86
        answer = evaluate([rule], [paper], {})[0]
        self.assertEqual((answer["mark"], answer["status"]), (None, "pending"))

    def test_clear_part_counts_when_another_part_needs_review(self):
        paper = scan(1, ("Q1. Plant cells have chloroplasts. Animal cells do not.", .3))
        question = evaluate([self.rule], [paper], {})[0]
        self.assertEqual(question["status"], "suggested")
        self.assertEqual(question["automatic_mark"], "1")
        self.assertEqual(totals([question])["graded"], "1")
        self.assertEqual([item["automatic"] for item in question["criterion_reasons"]], [True, False])


class MeaningGradingTests(TestCase):
    def test_supported_paraphrase_and_clear_omission_finish_question(self):
        from app.semantic import Support

        class Grader:
            def compare(self, answer, statements):
                first, second = statements
                return {first: Support(.99, .0, .01), second: Support(.03, .01, .96)}

        rule = Rule(id="Q5", kind="rubric", marks=2, criteria=[
            {"label": "Motion", "marks": 1, "model_answer": "Energy due to motion"},
            {"label": "Position", "marks": 1, "model_answer": "Energy due to position"},
        ])
        paper = scan(1, ("QS. Moving objects possess kinetic energy.", .33))
        question = evaluate([rule], [paper], {}, Grader())[0]
        self.assertEqual(question["status"], "automatic")
        self.assertEqual(question["criterion_marks"], ["1", "0"])
        self.assertIn("different words", question["criterion_reasons"][0]["detail"])
        self.assertIn("leaves out", question["criterion_reasons"][1]["detail"])

    def test_possible_unlabeled_continuation_prevents_a_confident_zero(self):
        class Grader:
            def compare(self, answer, statements):
                self.fail("The incomplete answer should stay in the review queue.")

        rule = Rule(id="Q5", kind="rubric", marks=1, criteria=[
            {"label": "Final energy", "marks": 1, "model_answer": "180 J"},
        ])
        page1 = scan(1, ("Q5. The energy is given by the formula.", .75))
        page2 = scan(2, ("Page 2", .1), ("The answer is 180 J.", .3), ("Q6. Sound.", .4))
        question = evaluate([rule], [page1, page2], {}, Grader())[0]
        self.assertEqual(question["status"], "pending")
