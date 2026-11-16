import uuid
from decimal import Decimal

from django.apps import apps
from django.core.exceptions import FieldError, ValidationError
from django.db import IntegrityError
from django.test import TestCase

from project.core.models import BaseModel
from project.curriculum.models import (
    Book,
    Note,
    Subject,
    SubjectCategory,
    SubjectStatus,
)


class SubjectModelTests(TestCase):
    """Unit tests for Subject model lifecycle, defaults, validations, and negative assertions."""

    def setUp(self):
        self.subject_data = {
            "code": "M01",
            "title": "Mathematics",
            "category": SubjectCategory.MODULE,
            "subcategory": "Part-66 Category A",
            "description": "Fundamental arithmetic, algebra, and geometry for aviation technicians.",
            "price": Decimal("150.00"),
            "duration": "30 Hours",
            "status": SubjectStatus.ACTIVE,
            "icon": "BookOpen",
        }

    def test_subject_creation_and_defaults(self):
        subject = Subject.objects.create(
            code="M02",
            title="Physics",
            category=SubjectCategory.MODULE,
        )
        self.assertIsInstance(subject.id, uuid.UUID)
        self.assertIsNotNone(subject.created_at)
        self.assertIsNotNone(subject.updated_at)
        self.assertEqual(subject.subcategory, "")
        self.assertEqual(subject.description, "")
        self.assertEqual(subject.price, Decimal("0.00"))
        self.assertEqual(subject.duration, "")
        self.assertEqual(subject.status, SubjectStatus.ACTIVE)
        self.assertEqual(subject.icon, "BookOpen")

    def test_subject_explicit_attributes(self):
        subject = Subject.objects.create(**self.subject_data)
        self.assertEqual(subject.code, "M01")
        self.assertEqual(subject.title, "Mathematics")
        self.assertEqual(subject.category, SubjectCategory.MODULE)
        self.assertEqual(subject.subcategory, "Part-66 Category A")
        self.assertEqual(subject.description, "Fundamental arithmetic, algebra, and geometry for aviation technicians.")
        self.assertEqual(subject.price, Decimal("150.00"))
        self.assertEqual(subject.duration, "30 Hours")
        self.assertEqual(subject.status, SubjectStatus.ACTIVE)
        self.assertEqual(subject.icon, "BookOpen")

    def test_subject_string_representation(self):
        subject = Subject.objects.create(**self.subject_data)
        self.assertEqual(str(subject), f"{subject.code} - {subject.title}")
        self.assertEqual(str(subject), "M01 - Mathematics")

    def test_subject_code_unique_constraint(self):
        Subject.objects.create(**self.subject_data)
        with self.assertRaises(IntegrityError):
            Subject.objects.create(
                code="M01",
                title="Duplicate Code Subject",
                category=SubjectCategory.COURSE,
            )

    def test_subject_category_choices_validation(self):
        self.assertEqual(SubjectCategory.COURSE, "course")
        self.assertEqual(SubjectCategory.MODULE, "module")
        self.assertEqual(SubjectCategory.COURSE.label, "EASA Part-145 / Part-M Course")
        self.assertEqual(SubjectCategory.MODULE.label, "EASA Part-66 Basic Module")

        invalid_subject = Subject(
            code="INVALID-CAT",
            title="Invalid Category Subject",
            category="non_existent_category",
        )
        with self.assertRaises(ValidationError) as ctx:
            invalid_subject.full_clean()
        self.assertIn("category", ctx.exception.message_dict)

    def test_subject_status_choices_validation(self):
        self.assertEqual(SubjectStatus.ACTIVE, "Active")
        self.assertEqual(SubjectStatus.DRAFT, "Draft")
        self.assertEqual(SubjectStatus.ARCHIVED, "Archived")

        invalid_subject = Subject(
            code="INVALID-STATUS",
            title="Invalid Status Subject",
            category=SubjectCategory.COURSE,
            status="UnknownStatus",
        )
        with self.assertRaises(ValidationError) as ctx:
            invalid_subject.full_clean()
        self.assertIn("status", ctx.exception.message_dict)

    def test_strict_absence_of_recertification_fields_and_methods(self):
        """Explicit negative assertions verifying complete omission of recertification logic per R1."""
        recert_attributes = [
            "last_certified",
            "recertification_interval_months",
            "recertification_date",
            "is_recertification_required",
            "recertification_status",
            "calculate_recertification",
            "recertify",
            "check_recertification",
        ]
        # Assert class level absence
        for attr in recert_attributes:
            self.assertFalse(
                hasattr(Subject, attr),
                f"Subject model class must not define recertification attribute '{attr}'",
            )

        # Assert instance level absence
        subject = Subject.objects.create(**self.subject_data)
        for attr in recert_attributes:
            self.assertFalse(
                hasattr(subject, attr),
                f"Subject model instance must not have recertification attribute '{attr}'",
            )

        # Assert meta fields inspection
        all_field_names = [f.name.lower() for f in Subject._meta.get_fields()]
        for field_name in all_field_names:
            self.assertNotIn("recert", field_name, f"Field '{field_name}' in Subject contains 'recert'")
            self.assertNotIn("certif", field_name, f"Field '{field_name}' in Subject contains 'certif'")

        # Assert ORM query rejecting recertification fields
        with self.assertRaises(FieldError):
            Subject.objects.filter(last_certified__isnull=False)

        with self.assertRaises(FieldError):
            Subject.objects.filter(recertification_interval_months__gt=12)


class BookModelTests(TestCase):
    """Unit tests for Book model persistence, reverse relations, cascades, and view-only restrictions."""

    def setUp(self):
        self.subject = Subject.objects.create(
            code="M03",
            title="Electrical Fundamentals",
            category=SubjectCategory.MODULE,
        )

    def test_book_creation_and_defaults(self):
        book = Book.objects.create(
            subject=self.subject,
            title="Electrical Fundamentals Volume 1",
        )
        self.assertIsInstance(book.id, uuid.UUID)
        self.assertIsNotNone(book.created_at)
        self.assertIsNotNone(book.updated_at)
        self.assertEqual(book.subject, self.subject)
        self.assertEqual(book.format, "PDF (upload)")
        self.assertEqual(book.pages, 0)
        self.assertEqual(book.file_name, "")
        self.assertEqual(book.file_size, "")
        self.assertFalse(bool(book.file))

    def test_book_explicit_attributes(self):
        book = Book.objects.create(
            subject=self.subject,
            title="Electrical Fundamentals Technical Handbook",
            format="PDF (upload)",
            file_name="m03_electrical_handbook.pdf",
            file_size="8.4 MB",
            pages=245,
        )
        self.assertEqual(book.title, "Electrical Fundamentals Technical Handbook")
        self.assertEqual(book.format, "PDF (upload)")
        self.assertEqual(book.file_name, "m03_electrical_handbook.pdf")
        self.assertEqual(book.file_size, "8.4 MB")
        self.assertEqual(book.pages, 245)

    def test_book_string_representation(self):
        book = Book.objects.create(
            subject=self.subject,
            title="Aircraft Electrical Systems",
        )
        self.assertEqual(str(book), "Aircraft Electrical Systems")

    def test_book_subject_reverse_relation_and_count(self):
        book1 = Book.objects.create(subject=self.subject, title="Book 1")
        book2 = Book.objects.create(subject=self.subject, title="Book 2")

        self.assertEqual(self.subject.books.count(), 2)
        self.assertIn(book1, self.subject.books.all())
        self.assertIn(book2, self.subject.books.all())

    def test_book_cascade_deletion(self):
        book = Book.objects.create(subject=self.subject, title="Cascading Book")
        book_id = book.id
        self.subject.delete()
        self.assertFalse(Book.objects.filter(id=book_id).exists())

    def test_book_view_only_negative_assertions(self):
        """Verify that Book model does NOT expose download endpoints, download flags, or recertification."""
        forbidden_attributes = [
            "download_url",
            "allow_download",
            "download_count",
            "is_downloadable",
            "last_certified",
            "recertification_interval_months",
        ]
        for attr in forbidden_attributes:
            self.assertFalse(hasattr(Book, attr), f"Book class must not define '{attr}'")

        book = Book.objects.create(subject=self.subject, title="Protected Book")
        for attr in forbidden_attributes:
            self.assertFalse(hasattr(book, attr), f"Book instance must not expose '{attr}'")

        all_fields = [f.name.lower() for f in Book._meta.get_fields()]
        for field in all_fields:
            self.assertNotIn("download", field, f"Book model field '{field}' contains 'download'")
            self.assertNotIn("recert", field, f"Book model field '{field}' contains 'recert'")


class NoteModelTests(TestCase):
    """Unit tests for Note model persistence, reverse relations, cascades, and ordering."""

    def setUp(self):
        self.subject = Subject.objects.create(
            code="M04",
            title="Electronic Fundamentals",
            category=SubjectCategory.MODULE,
        )

    def test_note_creation_and_defaults(self):
        note = Note.objects.create(
            subject=self.subject,
            title="Semiconductor Basics",
            content="Summary of p-n junction diodes and transistors.",
        )
        self.assertIsInstance(note.id, uuid.UUID)
        self.assertIsNotNone(note.created_at)
        self.assertIsNotNone(note.updated_at)
        self.assertEqual(note.subject, self.subject)
        self.assertEqual(note.read_time, "15 min")
        self.assertEqual(note.order, 0)
        self.assertEqual(note.content, "Summary of p-n junction diodes and transistors.")

    def test_note_explicit_attributes(self):
        note = Note.objects.create(
            subject=self.subject,
            title="Diodes & Rectifiers Revision",
            read_time="20 min",
            content="# Diodes\n- Forward bias\n- Reverse breakdown",
            order=2,
        )
        self.assertEqual(note.title, "Diodes & Rectifiers Revision")
        self.assertEqual(note.read_time, "20 min")
        self.assertEqual(note.order, 2)

    def test_note_string_representation(self):
        note = Note.objects.create(
            subject=self.subject,
            title="Printed Circuit Boards",
            content="PCB inspection points.",
        )
        self.assertEqual(str(note), "Printed Circuit Boards")

    def test_note_ordering(self):
        note2 = Note.objects.create(
            subject=self.subject,
            title="Advanced Topics",
            content="Advanced content",
            order=2,
        )
        note1 = Note.objects.create(
            subject=self.subject,
            title="Introductory Topics",
            content="Intro content",
            order=1,
        )
        notes = list(self.subject.notes.all())
        self.assertEqual(notes[0], note1)
        self.assertEqual(notes[1], note2)

    def test_note_subject_reverse_relation_and_cascade(self):
        note1 = Note.objects.create(subject=self.subject, title="Note 1", content="C1", order=1)
        note2 = Note.objects.create(subject=self.subject, title="Note 2", content="C2", order=2)

        self.assertEqual(self.subject.notes.count(), 2)
        self.assertIn(note1, self.subject.notes.all())
        self.assertIn(note2, self.subject.notes.all())

        note1_id = note1.id
        self.subject.delete()
        self.assertFalse(Note.objects.filter(id=note1_id).exists())


class CurriculumDomainIntegrityTests(TestCase):
    """Domain-wide integrity tests asserting BaseModel inheritance and total recertification omission."""

    def test_models_inherit_base_model(self):
        for model in [Subject, Book, Note]:
            self.assertTrue(
                issubclass(model, BaseModel),
                f"{model.__name__} must inherit from project.core.models.BaseModel",
            )

    def test_global_curriculum_recertification_absence(self):
        curriculum_config = apps.get_app_config("curriculum")
        for model in curriculum_config.get_models():
            field_names = [f.name.lower() for f in model._meta.get_fields()]
            for name in field_names:
                self.assertNotIn(
                    "recert",
                    name,
                    f"Model {model.__name__} has prohibited recertification field '{name}'",
                )
