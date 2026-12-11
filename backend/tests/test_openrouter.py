from decimal import Decimal
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError

from app.class_grading import Rule, evaluate
from app.openrouter import HostedGrading, InvalidGrade, OpenRouterUnavailable, grade_request, verified_scores
from app.semantic import Support
from test_class_grading import scan


def criterion(index=0, mark="1", quote="energy in a moving object", verdict="scored"):
    return {"index": index, "verdict": verdict, "mark": mark, "reason": "The answer links energy to motion.",
            "quote": quote}


def response(*items):
    return json.dumps({"criteria": items})


class OpenRouterTests(TestCase):
    def test_api_sends_structured_request_with_retention_filters(self):
        content = response(criterion())
        raw = {"choices": [{"finish_reason": "stop", "message": {"content": content}}]}
        with patch("app.openrouter.build_opener") as opener:
            opener.return_value.open.return_value = BytesIO(json.dumps(raw).encode())
            paper = {"question": "Define kinetic energy.", "answer": "energy in a moving object", "criteria": []}
            self.assertEqual(grade_request("fixture-key", paper), content)
        outgoing = opener.return_value.open.call_args.args[0]
        payload = json.loads(outgoing.data)
        self.assertEqual(payload["model"], "qwen/qwen3.5-9b")
        self.assertEqual(payload["provider"], {"zdr": True, "data_collection": "deny", "require_parameters": True})
        self.assertEqual(json.loads(payload["messages"][1]["content"]), paper)
        self.assertTrue(payload["response_format"]["json_schema"]["strict"])

    def test_rejects_overcredit_made_up_evidence_and_unknown_scoring(self):
        paper = {"answer": "It is energy in a moving object.", "criteria": [{"index": 0, "maximum": "1"}]}
        scores = verified_scores(response(criterion(mark="0.5")), paper)
        self.assertEqual(scores[0].mark, Decimal("0.5"))
        self.assertIn("energy in a moving object", scores[0].detail)
        for item in (criterion(mark="2"), criterion(quote="energy of motion"), criterion(quote=""),
                     criterion(index=1), criterion(verdict="unknown"), criterion(verdict="uncertain")):
            with self.subTest(item=item), self.assertRaises(InvalidGrade):
                verified_scores(response(item), paper)
        with self.assertRaises(InvalidGrade):
            verified_scores(response(criterion(), criterion()), paper)

    def test_timeout_and_rate_limit_are_provider_failures(self):
        for error, message in (
            (TimeoutError(), "timed out"),
            (HTTPError("", 429, "Too many requests", {}, None), "rate limit"),
        ):
            with self.subTest(error=error), patch("app.openrouter.build_opener") as opener:
                opener.return_value.open.side_effect = error
                with self.assertRaisesRegex(OpenRouterUnavailable, message):
                    grade_request("fixture-key", {})

    def test_provider_error_inside_completion_switches_to_fallback(self):
        with patch("app.openrouter.build_opener") as opener:
            opener.return_value.open.return_value = BytesIO(b'{"choices":[{"finish_reason":"error"}]}')
            with self.assertRaisesRegex(OpenRouterUnavailable, "provider error"):
                grade_request("fixture-key", {})

    def test_provider_failure_switches_remaining_answers_to_local_model(self):
        calls = []

        class LocalModel:
            def compare(self, answer, statements):
                calls.append("DeBERTa")
                return {statement: Support(.99, .0, .01) for statement in statements}

        rules = [Rule(id=f"Q{number}", kind="rubric", marks=1, criteria=[
            {"label": "Kinetic energy", "marks": 1, "model_answer": "Energy due to motion"},
        ]) for number in (1, 2, 3)]
        book = [scan(1, ("Q1. It is energy in a moving object.", .3),
                     ("Q2. Moving objects possess kinetic energy.", .4),
                     ("Q3. Motion gives a body kinetic energy.", .5))]

        def remote(_key, _paper):
            calls.append("Qwen")
            if len(calls) > 1:
                raise OpenRouterUnavailable("OpenRouter reached a rate limit.")
            return response(criterion())

        with (
            TemporaryDirectory() as directory,
            patch("app.openrouter.DATA", Path(directory)),
            patch("app.openrouter.grade_request", side_effect=remote),
        ):
            hosted = HostedGrading("class-fallback", set())
            results = evaluate(rules, book, {}, LocalModel(),
                               written_scores=lambda rule, answer: hosted.grade(rule, answer, "key"))
            self.assertEqual(hosted.graded, 1)
            self.assertIn("rate limit", hosted.fallback_reason)
            self.assertEqual(calls, ["Qwen", "Qwen", "DeBERTa", "DeBERTa"])
            self.assertEqual([result["criterion_reasons"][0]["model"] for result in results],
                             ["Qwen", "DeBERTa", "DeBERTa"])
            self.assertEqual([result["mark"] for result in results], ["1", "1", "1"])
            self.assertEqual(evaluate(rules, book, {}, LocalModel(), written_scores=hosted.read), results)

    def test_grades_durable_results_without_sending_identifiers_or_visual_criteria(self):
        book = scan(1, ("Q1. Anu Singh 00091 writes energy in a moving object.", .4),
                    ("Q2. B", .5), ("Q3. Low quality text.", .65))
        book.page.regions[-1]["confidence"] = .8
        rules = [
            Rule(id="Q1", kind="rubric", prompt="Define kinetic energy.", marks=3, criteria=[
                {"label": "Energy of motion", "marks": 1, "model_answer": "Energy due to motion."},
                {"label": "Draw a diagram", "marks": 1},
                {"label": "Teacher only", "marks": 1, "keywords": []},
            ]),
            Rule(id="Q2", kind="mcq", marks=1, accepted=["B"]),
            Rule(id="Q3", kind="rubric", marks=1, criteria=[{"label": "Term", "marks": 1}]),
        ]
        with TemporaryDirectory() as directory, patch("app.openrouter.DATA", Path(directory)), \
                patch("app.openrouter.grade_request", return_value=response(criterion())) as request:
            hosted = HostedGrading("test-scope", {"Anu Singh", "00091"})
            evaluate(rules, [book], {}, written_scores=hosted.read)
            request.assert_not_called()
            results = evaluate(rules, [book], {}, written_scores=lambda rule, text: hosted.grade(rule, text, "key"))
            request.assert_called_once()
            transmitted = request.call_args.args[1]
            self.assertEqual(set(transmitted), {"question", "answer", "criteria"})
            self.assertEqual(transmitted["answer"], "[redacted] [redacted] writes energy in a moving object.")
            self.assertEqual([item["index"] for item in transmitted["criteria"]], [0])
            self.assertEqual([q["status"] for q in results], ["suggested", "automatic", "pending"])
            self.assertEqual(results[0]["criterion_marks"], ["1", None, None])
            self.assertEqual(results[0]["automatic_mark"], "1")
            request.reset_mock()
            reopened = HostedGrading("test-scope", {"Anu Singh", "00091"})
            self.assertEqual(evaluate(rules, [book], {}, written_scores=reopened.read), results)
            evaluate(rules, [book], {}, written_scores=lambda rule, text: reopened.grade(rule, text, "key"))
            request.assert_not_called()

    def test_uncertain_remains_for_review_and_invalid_reply_can_be_retried(self):
        rule = Rule(id="Q1", kind="rubric", marks=1, criteria=[
            {"label": "Energy of motion", "marks": 1, "keywords": ["moving object"]},
        ])
        book = [scan(1, ("Q1. It is energy in a moving object.", .4))]
        uncertain = response(criterion(mark="", quote="", verdict="uncertain"))
        with TemporaryDirectory() as directory, patch("app.openrouter.DATA", Path(directory)), \
                patch("app.openrouter.grade_request", side_effect=["invalid", uncertain]) as request:
            hosted = HostedGrading("retry", set())
            score = lambda rule, answer: hosted.grade(rule, answer, "key")
            self.assertEqual(evaluate([rule], book, {}, written_scores=score)[0]["status"], "automatic")
            self.assertEqual(hosted.invalid, 1)
            with patch("app.semantic.SemanticGrader", autospec=True) as local:
                result = evaluate([rule], book, {}, local.return_value, written_scores=score)[0]
                local.return_value.compare.assert_not_called()
            self.assertEqual(result["status"], "pending")
            self.assertIsNone(result["mark"])
            self.assertEqual(request.call_count, 2)
