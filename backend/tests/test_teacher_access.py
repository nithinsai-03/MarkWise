from datetime import timedelta
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import UUID
from zipfile import ZipFile

import pymupdf
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, select, update

from app.auth import SESSION_COOKIE
from app.main import app
from app.models import Base, Exam, LoginSession, Page, Session, Upload, engine, now, upload_directory
from app.teacher_accounts import claim_legacy, create_teacher

API = "/api/v1"
PASSWORD = "a long fixture password"


def exam_pdf(text: str) -> bytes:
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((30, 55), text)
        return doc.tobytes()


class TeacherAccessTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        directory = Path(temporary.name)
        test_engine = create_engine(f"sqlite:///{directory / 'test.db'}")
        self.addCleanup(test_engine.dispose)
        Session.configure(bind=test_engine)
        self.addCleanup(Session.configure, bind=engine)
        Base.metadata.create_all(test_engine)
        self.enterContext(patch("app.config.DATA", directory))
        self.enterContext(patch("app.openrouter.DATA", directory))
        self.enterContext(patch.dict("app.auth._attempts", clear=True))
        with Session.begin() as db:
            self.teacher = create_teacher(db, "teacher-one@example.test", PASSWORD)
            self.other_teacher = create_teacher(db, "teacher-two@example.test", PASSWORD)
        self.a = self.enterContext(TestClient(app))
        self.b = self.enterContext(TestClient(app))
        self.anonymous = self.enterContext(TestClient(app))

    def call(self, client, method, path, status=200, **kwargs):
        result = client.request(method, API + path, **kwargs)
        self.assertEqual(result.status_code, status, (path, result.text[:600]))
        return result

    def sign_in(self, client, teacher):
        return self.call(client, "POST", "/auth/login", json={"email": teacher.email, "password": PASSWORD})

    def test_login_cookie_expiry_logout_and_cross_origin_mutation(self):
        self.call(self.anonymous, "GET", "/exams", 401)
        invalid = self.call(self.a, "POST", "/auth/login", 422, json={"email": "x", "password": "x" * 257})
        self.assertNotIn("x" * 257, invalid.text)
        self.call(self.a, "POST", "/auth/login", 401, json={"email": self.teacher.email, "password": "invalid"})
        login = self.sign_in(self.a, self.teacher)
        self.assertEqual(login.json(), {"id": str(self.teacher.id), "email": self.teacher.email})
        self.assertIn("HttpOnly", login.headers["set-cookie"])
        self.assertIn("SameSite=lax", login.headers["set-cookie"])
        self.assertEqual(login.headers["cache-control"], "no-store")
        token = self.a.cookies.get(SESSION_COOKIE)
        self.assertIsNotNone(token)
        with Session() as db:
            self.assertNotEqual(db.scalar(select(LoginSession.token_hash)), token)
        self.call(self.a, "POST", "/exams", 403, headers={"Origin": "https://unrelated.example"},
                  json={"name": "Cross-origin exam"})
        self.call(self.a, "POST", "/auth/logout")
        self.call(self.anonymous, "GET", "/auth/me", 401, headers={"Cookie": f"{SESSION_COOKIE}={token}"})
        self.sign_in(self.b, self.other_teacher)
        with Session.begin() as db:
            db.execute(update(LoginSession).values(expires_at=now() - timedelta(seconds=1)))
        self.call(self.b, "GET", "/exams", 401)

    def test_exam_listing_ownership_and_unassigned_legacy_records(self):
        self.sign_in(self.a, self.teacher)
        self.sign_in(self.b, self.other_teacher)
        first = self.call(self.a, "POST", "/exams", 201, json={"name": "Teacher one's exam"}).json()
        second = self.call(self.b, "POST", "/exams", 201, json={"name": "Teacher two's exam"}).json()
        with Session.begin() as db:
            legacy = Exam(name="Legacy exam")
            db.add(legacy)
        self.assertEqual(self.call(self.a, "GET", "/exams").json(), [first])
        self.assertEqual(self.call(self.b, "GET", "/exams").json(), [second])
        self.call(self.a, "GET", f"/exams/{second['id']}", 404)
        self.call(self.b, "GET", f"/exams/{first['id']}", 404)
        self.call(self.a, "GET", f"/exams/{legacy.id}", 404)
        with Session.begin() as db:
            claim_legacy(db, self.teacher, [legacy.id], [])
        self.call(self.a, "GET", f"/exams/{legacy.id}")
        self.call(self.b, "GET", f"/exams/{legacy.id}", 404)
        with self.assertRaisesRegex(ValueError, "already has an owner"), Session.begin() as db:
            claim_legacy(db, self.other_teacher, [legacy.id], [])

    def ready_upload(self, path, text, regions=(), barcode=()):
        response = self.call(self.a, "POST", path, 202, files={"file": ("sheet.pdf", exam_pdf(text), "application/pdf")})
        upload_id = UUID(response.json()["id"])
        with Session.begin() as db:
            upload = db.get(Upload, upload_id)
            upload.status, upload.attempt = "ready", 1
            db.add(Page(upload_id=upload_id, number=1, attempt=1, width=320, height=480,
                        text=text, regions=[{"text": line, "bbox": [.1, top, .7, .02]} for line, top in regions],
                        barcodes=list(barcode), flags=[]))
        directory = upload_directory(upload_id) / "1"
        directory.mkdir()
        with Image.new("RGB", (320, 480), "white") as image:
            for variant in ("original", "enhanced"):
                image.save(directory / f"1-{variant}.png")
        return upload_id

    def test_scans_marks_page_changes_and_report_downloads_require_exam_ownership(self):
        self.sign_in(self.a, self.teacher)
        self.sign_in(self.b, self.other_teacher)
        exam = self.call(self.a, "POST", "/exams", 201, json={"name": "Private exam"}).json()
        root = f"/exams/{exam['id']}"
        student = "00421"
        self.ready_upload(f"{root}/files/question-paper", "Q1. Choose a letter.")
        self.ready_upload(f"{root}/files/marking-guide", "Q1 | mcq | 1 | B")
        sheet = self.ready_upload(f"{root}/files/students", "Q1. B", (("Student ID: 00421", .08), ("Q1. B", .38)),
                                  (student,))
        guide = self.call(self.a, "GET", f"{root}/rubric").json()
        self.call(self.a, "POST", f"{root}/rubric", json={"revision": guide["revision"], "questions": guide["suggestions"]})
        person = f"{root}/students/{student}"
        detail = self.call(self.a, "GET", person).json()
        page = detail["pages"][0]
        review = {"source": detail["source"], "revision": detail["revision"], "question_id": "Q1", "answer": "B",
                  "page_key": page["key"], "region": 1, "status": "reviewed"}
        self.assertEqual(self.call(self.a, "POST", f"{person}/review", json=review).json()["questions"][0]["mark"], "1")
        with pymupdf.open(stream=self.call(self.a, "GET", f"{person}/report.pdf").content, filetype="pdf") as report:
            self.assertIn("Answer sheet analysis", report[0].get_text())
        with ZipFile(BytesIO(self.call(self.a, "GET", f"{root}/reports.zip").content)) as reports:
            self.assertEqual(reports.namelist(), [f"student-{student}-report.pdf"])
        self.assertIn(student, self.call(self.a, "GET", f"{root}/marks.csv").text)
        private_gets = [
            root, f"{root}/rubric", person, f"{person}/paper.pdf", f"{person}/report.pdf",
            f"{root}/reports.zip", f"{root}/marks.csv", f"/uploads/{sheet}", f"/uploads/{sheet}/original",
            f"/uploads/{sheet}/pages/1/image?version=1&enhanced=true", f"/grading/{sheet}",
        ]
        for path in private_gets:
            with self.subTest(path=path):
                self.call(self.b, "GET", path, 404)
                self.call(self.anonymous, "GET", path, 401)
        for path, body in (
            (f"{person}/review", review),
            (f"{person}/grade-written", {"exam_revision": guide["revision"] + 1}),
            (f"{root}/rubric", {"revision": guide["revision"] + 1, "questions": guide["suggestions"]}),
            (f"{root}/pages/{page['key']}/assignment", {"revision": guide["revision"] + 1, "assignment": None}),
        ):
            self.call(self.b, "POST", path, 404, json=body)
        self.call(self.b, "POST", f"/uploads/{sheet}/retry", 404)
        self.call(self.b, "POST", f"{root}/files/students", 404,
                  files={"file": ("sheet.pdf", exam_pdf("Private file"), "application/pdf")})
        self.call(self.a, "GET", f"/uploads/{sheet}/pages/1/image?version=1&enhanced=true")
        self.call(self.a, "GET", f"/uploads/{sheet}/original")

    def test_reader_uploads_and_sample_marks_are_private(self):
        self.sign_in(self.a, self.teacher)
        self.sign_in(self.b, self.other_teacher)
        upload = self.ready_upload("/uploads", "Private reader scan")
        first = self.call(self.a, "GET", "/uploads").json()
        self.assertEqual([item["id"] for item in first["uploads"]], [str(upload)])
        self.assertEqual(self.call(self.b, "GET", "/uploads").json()["stats"]["files"], 0)
        self.call(self.b, "GET", f"/uploads/{upload}", 404)
        path = "/grading/sample-preview"
        draft = self.call(self.a, "GET", path).json()
        self.call(self.a, "POST", path, json={
            "source_version": draft["source_version"], "revision": 0, "question_id": draft["questions"][0]["id"],
            "answer": "B", "status": "pending",
        })
        self.assertEqual(self.call(self.a, "GET", path).json()["revision"], 1)
        self.assertEqual(self.call(self.b, "GET", path).json()["revision"], 0)
