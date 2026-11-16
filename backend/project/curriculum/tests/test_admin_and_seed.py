from io import StringIO
from unittest.mock import patch

from django.contrib import admin
from django.core.management import call_command
from django.db.models import Count
from rest_framework import status

from project.curriculum.models import (
    Book,
    Note,
    Subject,
    SubjectCategory,
    SubjectStatus,
)
from project.curriculum.tests.base import BaseCurriculumTestCase


class CurriculumAdminAndSeedTestCase(BaseCurriculumTestCase):
    """Management command seed_curriculum and Django Admin interface tests per R3 & R4."""

    # ==========================================
    # 1. Database Seeding Tests
    # ==========================================

    def test_seed_curriculum_command_execution(self):
        """TC-T1-SEED-01: seed_curriculum populates exactly 24 subjects, 25 books, 25 notes."""
        out = StringIO()
        call_command("seed_curriculum", stdout=out)

        self.assertEqual(Subject.objects.count(), 24)
        self.assertEqual(Subject.objects.filter(category=SubjectCategory.COURSE).count(), 6)
        self.assertEqual(Subject.objects.filter(category=SubjectCategory.MODULE).count(), 18)
        self.assertEqual(Book.objects.count(), 25)
        self.assertEqual(Note.objects.count(), 25)

    def test_seed_curriculum_verifies_all_6_course_codes(self):
        """TC-T1-SEED-02: All 6 Part-145 courses are seeded."""
        call_command("seed_curriculum", stdout=StringIO())

        expected_course_codes = [
            "EASA-SMS-HF",
            "EASA-FTS-PH2",
            "EASA-EWIS-TG",
            "CFM-56-FAM",
            "AIR-HD-OPS",
            "EASA-TTT-147",
        ]
        for code in expected_course_codes:
            self.assertTrue(
                Subject.objects.filter(code=code, category=SubjectCategory.COURSE).exists(),
                f"Missing required Part-145 course: {code}",
            )

    def test_seed_curriculum_verifies_all_18_module_codes(self):
        """TC-T1-SEED-03: All 18 Part-66 modules (M01-M18) are seeded."""
        call_command("seed_curriculum", stdout=StringIO())

        for i in range(1, 19):
            code = f"PART66-M{i:02d}"
            self.assertTrue(
                Subject.objects.filter(code=code, category=SubjectCategory.MODULE).exists(),
                f"Missing required Part-66 module: {code}",
            )

    def test_seed_curriculum_zero_recertification_data(self):
        """TC-T1-SEED-04: Inspect all 24 seeded subjects to verify zero recertification data."""
        call_command("seed_curriculum", stdout=StringIO())

        for subject in Subject.objects.all():
            self.assertFalse(hasattr(subject, "last_certified"))
            self.assertFalse(hasattr(subject, "recertification_interval_months"))
            self.assertFalse(hasattr(subject, "recertification_status"))
            self.assertEqual(subject.status, SubjectStatus.ACTIVE)
            self.assertGreater(subject.price, 0)
            self.assertTrue(len(subject.title) > 0)

    def test_seed_curriculum_stdout_summary(self):
        """TC-T1-SEED-05: Command stdout reports human-readable summary."""
        out = StringIO()
        call_command("seed_curriculum", stdout=out)
        output_text = out.getvalue()

        self.assertIn("24", output_text)
        self.assertIn("25", output_text)

    def test_seed_curriculum_idempotency_consecutive_runs(self):
        """TC-T2-SEED-01: Executing seed_curriculum consecutively yields invariant counts and 0 duplicates."""
        call_command("seed_curriculum", stdout=StringIO())
        self.assertEqual(Subject.objects.count(), 24)

        call_command("seed_curriculum", stdout=StringIO())
        self.assertEqual(Subject.objects.count(), 24)
        self.assertEqual(Book.objects.count(), 25)
        self.assertEqual(Note.objects.count(), 25)

        duplicates = Subject.objects.values("code").annotate(c=Count("code")).filter(c__gt=1)
        self.assertEqual(duplicates.count(), 0)

    def test_seed_curriculum_with_preexisting_partial_subjects(self):
        """TC-T2-SEED-02: Seeding into a database with existing subjects updates or preserves safely."""
        Subject.objects.create(
            code="PART66-M01",
            title="Pre-existing Math Module",
            category=SubjectCategory.MODULE,
        )
        Subject.objects.create(
            code="EASA-SMS-HF",
            title="Pre-existing SMS Course",
            category=SubjectCategory.COURSE,
        )
        self.assertEqual(Subject.objects.count(), 2)

        call_command("seed_curriculum", stdout=StringIO())
        self.assertEqual(Subject.objects.count(), 24)
        self.assertEqual(Subject.objects.filter(code="PART66-M01").count(), 1)

    def test_seed_curriculum_books_and_notes_fk_integrity(self):
        """TC-T2-SEED-03: All seeded books and notes reference valid subjects with complete metadata."""
        call_command("seed_curriculum", stdout=StringIO())

        for book in Book.objects.all():
            self.assertIsNotNone(book.subject_id)
            self.assertTrue(Subject.objects.filter(id=book.subject_id).exists())
            self.assertEqual(book.format, "PDF (upload)")
            self.assertTrue(len(book.file_name) > 0)
            self.assertGreater(book.pages, 0)

        for note in Note.objects.all():
            self.assertIsNotNone(note.subject_id)
            self.assertTrue(Subject.objects.filter(id=note.subject_id).exists())
            self.assertTrue(len(note.content) > 0)
            self.assertTrue(len(note.read_time) > 0)

    def test_seed_curriculum_transactional_atomicity_on_failure(self):
        """TC-T2-SEED-04: Simulated database exception triggers atomic rollback."""
        with patch.object(Book.objects, "update_or_create", side_effect=RuntimeError("Simulated DB Crash")):
            with self.assertRaises(RuntimeError):
                call_command("seed_curriculum", stdout=StringIO())

        self.assertEqual(Subject.objects.count(), 0)
        self.assertEqual(Book.objects.count(), 0)
        self.assertEqual(Note.objects.count(), 0)

    # ==========================================
    # 2. Django Admin Interface Tests
    # ==========================================

    def test_admin_site_curriculum_models_registered(self):
        """TC-T1-ADM-01: Subject, Book, Note models are registered on Django admin site."""
        self.assertTrue(admin.site.is_registered(Subject), "Subject is not registered in Django admin")
        self.assertTrue(admin.site.is_registered(Book), "Book is not registered in Django admin")
        self.assertTrue(admin.site.is_registered(Note), "Note is not registered in Django admin")

    def test_admin_subject_changeform_renders_inlines(self):
        """TC-T1-ADM-02: Subject admin change form renders inline forms for books and notes."""
        self.client.force_login(self.admin_user)
        response = self.client.get("/admin/curriculum/subject/add/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        content = response.content.decode("utf-8").lower()
        self.assertTrue("book" in content or "books" in content, "Book inline not rendered on SubjectAdmin")
        self.assertTrue("note" in content or "notes" in content, "Note inline not rendered on SubjectAdmin")

    def test_admin_forms_omit_recertification_fields(self):
        """TC-T1-ADM-03: SubjectAdmin configuration strictly omits recertification fields."""
        subject_admin = admin.site._registry.get(Subject)
        self.assertIsNotNone(subject_admin)

        admin_fields = []
        if hasattr(subject_admin, "fields") and subject_admin.fields:
            admin_fields.extend(subject_admin.fields)
        if hasattr(subject_admin, "list_display") and subject_admin.list_display:
            admin_fields.extend(subject_admin.list_display)
        if hasattr(subject_admin, "readonly_fields") and subject_admin.readonly_fields:
            admin_fields.extend(subject_admin.readonly_fields)

        for f in admin_fields:
            self.assertNotIn("recert", str(f).lower())
            self.assertNotIn("certified", str(f).lower())

    def test_non_staff_student_denied_admin_access(self):
        """TC-T2-ADM-01: Non-staff student is denied access to Django admin."""
        self.client.force_login(self.student_user)
        response = self.client.get("/admin/curriculum/subject/")
        # Django admin redirects non-staff to login (302)
        self.assertEqual(response.status_code, status.HTTP_302_FOUND)

    def test_admin_search_and_filters_configured(self):
        """TC-T2-ADM-02: SubjectAdmin has search fields and filters properly configured."""
        subject_admin = admin.site._registry.get(Subject)
        self.assertIsNotNone(subject_admin)
        self.assertTrue(hasattr(subject_admin, "list_filter") and len(subject_admin.list_filter) > 0)
        self.assertTrue(hasattr(subject_admin, "search_fields") and len(subject_admin.search_fields) > 0)
