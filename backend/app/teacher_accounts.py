"""Provision teacher accounts and assign legacy records from a trusted terminal."""
from argparse import ArgumentParser
from getpass import getpass
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DatabaseSession

from .auth import EMAIL, hash_password, normalize_email
from .models import Account, Exam, ExamFile, Session, Upload


def create_teacher(db: DatabaseSession, email: str, password: str) -> Account:
    email = normalize_email(email)
    if len(email) > 254 or not EMAIL.fullmatch(email):
        raise ValueError("Enter a valid email address.")
    teacher = Account(email=email, password_hash=hash_password(password), role="teacher")
    db.add(teacher)
    db.flush()
    return teacher


def claim_legacy(db: DatabaseSession, teacher: Account, exams: list[UUID], uploads: list[UUID]) -> None:
    scan_ids = set(uploads)
    for upload_id in uploads:
        if db.get(ExamFile, upload_id):
            raise ValueError(f"Scan {upload_id} belongs to an exam. Claim the exam to include its scans.")
    for exam_id in set(exams):
        result = db.execute(update(Exam).where(
            Exam.id == exam_id, Exam.owner_id.is_(None),
        ).values(owner_id=teacher.id))
        if result.rowcount != 1:
            raise ValueError(f"Exam {exam_id} does not exist or already has an owner.")
        scan_ids.update(db.scalars(select(ExamFile.upload_id).where(ExamFile.exam_id == exam_id)))
    for upload_id in scan_ids:
        result = db.execute(update(Upload).where(
            Upload.id == upload_id, Upload.owner_id.is_(None),
        ).values(owner_id=teacher.id))
        if result.rowcount != 1:
            raise ValueError(f"Scan {upload_id} does not exist or already has an owner.")


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="command", required=True)
    create = subcommands.add_parser("create", help="Create a teacher login")
    create.add_argument("email")
    claim = subcommands.add_parser("claim", help="Assign existing unowned exams or reader uploads")
    claim.add_argument("email")
    claim.add_argument("--exam", action="append", default=[], type=UUID)
    claim.add_argument("--upload", action="append", default=[], type=UUID)
    args = parser.parse_args()
    try:
        if args.command == "create":
            password = getpass("New password: ")
            if password != getpass("Confirm password: "):
                raise ValueError("The passwords do not match.")
            with Session.begin() as db:
                teacher = create_teacher(db, args.email, password)
            print(f"Created teacher account {teacher.email}.")
        else:
            if not (args.exam or args.upload):
                raise ValueError("Specify at least one --exam or --upload ID.")
            with Session.begin() as db:
                teacher = db.scalar(select(Account).where(Account.email == normalize_email(args.email),
                                                          Account.role == "teacher"))
                if teacher is None:
                    raise ValueError("Teacher account not found.")
                claim_legacy(db, teacher, args.exam, args.upload)
            print(f"Assigned the selected records to {teacher.email}.")
    except IntegrityError:
        parser.exit(1, "An account with that email already exists.\n")
    except ValueError as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
