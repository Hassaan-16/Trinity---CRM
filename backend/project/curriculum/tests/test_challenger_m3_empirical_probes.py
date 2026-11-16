import re
from io import StringIO
from decimal import Decimal
from unittest.mock import patch

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db.models import Count
from rest_framework import status

from project.curriculum.admin import BookInline, NoteInline, SubjectAdmin, BookAdmin, NoteAdmin
from project.curriculum.models import (
    Book,
    Note,
    Subject,
    SubjectCategory,
    SubjectStatus,
)
from project.curriculum.tests.base import BaseCurriculumTestCase
from project.users.models import UserRole

User = get_user_model()


class CurriculumMilestone3ChallengerTestCase(BaseCurriculumTestCase):
    """
    Empirical Adversarial Stress Harness for Milestone 3:
    Django Admin Interface & Database Seeding Command.

    Challenges:
    - Admin Registration & URL changelist/changeform completeness
    - Absolute recertification decontamination across forms, attributes, and payloads
    - Non-staff user permission boundaries and denial verification
    - SubjectAdmin inline formsets (BookInline, NoteInline) operations & transactional integrity
    - Input sanitization and robustness against malicious search/filter parameters
    - seed_curriculum idempotency, integrity, and mutation resilience
    """

    # =========================================================================
    # Group 1: Admin Site Registration & Complete Route Probing
    # =========================================================================

    def test_challenge_admin_registration_classes(self):
        """TC-CHALLENGE-M3-01: Verify registration of Subject, Book, Note with designated admin classes."""
        self.assertTrue(admin.site.is_registered(Subject))
        self.assertTrue(admin.site.is_registered(Book))
        self.assertTrue(admin.site.is_registered(Note))

        self.assertIsInstance(admin.site._registry[Subject], SubjectAdmin)
        self.assertIsInstance(admin.site._registry[Book], BookAdmin)
        self.assertIsInstance(admin.site._registry[Note], NoteAdmin)

    def test_challenge_admin_all_urls_accessible_by_admin(self):
        """TC-CHALLENGE-M3-02: Changelist, Add, Change, Delete, History URLs respond 200 OK for admin."""
        self.client.force_login(self.admin_user)

        subject = self.create_sample_subject(code="ADM-SUB-01")
        book = self.create_sample_book(subject=subject, title="ADM Book 01")
        note = self.create_sample_note(subject=subject, title="ADM Note 01")

        models_and_instances = [
            ("subject", subject.pk),
            ("book", book.pk),
            ("note", note.pk),
        ]

        for model_name, pk in models_and_instances:
            # 1. Changelist
            res_list = self.client.get(f"/admin/curriculum/{model_name}/")
            self.assertEqual(
                res_list.status_code,
                status.HTTP_200_OK,
                f"Failed changelist for {model_name}: {res_list.status_code}",
            )

            # 2. Add
            res_add = self.client.get(f"/admin/curriculum/{model_name}/add/")
            self.assertEqual(
                res_add.status_code,
                status.HTTP_200_OK,
                f"Failed add view for {model_name}: {res_add.status_code}",
            )

            # 3. Change
            res_change = self.client.get(f"/admin/curriculum/{model_name}/{pk}/change/")
            self.assertEqual(
                res_change.status_code,
                status.HTTP_200_OK,
                f"Failed change view for {model_name}: {res_change.status_code}",
            )

            # 4. History
            res_hist = self.client.get(f"/admin/curriculum/{model_name}/{pk}/history/")
            self.assertEqual(
                res_hist.status_code,
                status.HTTP_200_OK,
                f"Failed history view for {model_name}: {res_hist.status_code}",
            )

            # 5. Delete confirmation page
            res_del = self.client.get(f"/admin/curriculum/{model_name}/{pk}/delete/")
            self.assertEqual(
                res_del.status_code,
                status.HTTP_200_OK,
                f"Failed delete view for {model_name}: {res_del.status_code}",
            )

    def test_challenge_subject_admin_list_display_columns(self):
        """TC-CHALLENGE-M3-03: SubjectAdmin displays required columns."""
        subject_admin = admin.site._registry[Subject]
        expected_cols = ["code", "title", "category", "subcategory", "price", "duration", "status"]
        for col in expected_cols:
            self.assertIn(
                col,
                subject_admin.list_display,
                f"Column {col} missing from SubjectAdmin.list_display",
            )

    def test_challenge_book_admin_list_display_columns(self):
        """TC-CHALLENGE-M3-04: BookAdmin displays required columns."""
        book_admin = admin.site._registry[Book]
        expected_cols = ["title", "subject", "format", "file_name", "file_size", "pages", "created_at"]
        for col in expected_cols:
            self.assertIn(
                col,
                book_admin.list_display,
                f"Column {col} missing from BookAdmin.list_display",
            )

    def test_challenge_note_admin_list_display_columns(self):
        """TC-CHALLENGE-M3-05: NoteAdmin displays required columns."""
        note_admin = admin.site._registry[Note]
        expected_cols = ["order", "title", "subject", "read_time", "created_at"]
        for col in expected_cols:
            self.assertIn(
                col,
                note_admin.list_display,
                f"Column {col} missing from NoteAdmin.list_display",
            )

    # =========================================================================
    # Group 2: Adversarial Recertification Purity & Decontamination Probes
    # =========================================================================

    def test_challenge_admin_classes_static_recert_inspection(self):
        """TC-CHALLENGE-M3-06: Exhaustive inspection of admin classes for recertification remnants."""
        admin_classes = [SubjectAdmin, BookAdmin, NoteAdmin, BookInline, NoteInline]
        forbidden_substrings = ["recert", "certified", "recertification", "recert_badge"]

        for cls in admin_classes:
            for attr_name in dir(cls):
                if attr_name.startswith("__"):
                    continue
                attr_val = getattr(cls, attr_name)
                # Check attribute name
                for forbidden in forbidden_substrings:
                    self.assertNotIn(
                        forbidden,
                        attr_name.lower(),
                        f"Found forbidden attribute name '{attr_name}' on {cls.__name__}",
                    )
                # If tuple/list (e.g. list_display, list_filter, search_fields)
                if isinstance(attr_val, (list, tuple)):
                    for item in attr_val:
                        item_str = str(item).lower()
                        for forbidden in forbidden_substrings:
                            self.assertNotIn(
                                forbidden,
                                item_str,
                                f"Found forbidden item '{item}' in {attr_name} of {cls.__name__}",
                            )

    def test_challenge_rendered_html_recert_omission(self):
        """TC-CHALLENGE-M3-07: Subject, Book, Note changelist & changeform HTML has zero recert traces."""
        self.client.force_login(self.admin_user)
        subject = self.create_sample_subject(code="HTML-PROBE-01")
        book = self.create_sample_book(subject=subject, title="HTML Book 01")
        note = self.create_sample_note(subject=subject, title="HTML Note 01")

        urls_to_test = [
            "/admin/curriculum/subject/",
            "/admin/curriculum/subject/add/",
            f"/admin/curriculum/subject/{subject.pk}/change/",
            "/admin/curriculum/book/",
            "/admin/curriculum/book/add/",
            f"/admin/curriculum/book/{book.pk}/change/",
            "/admin/curriculum/note/",
            "/admin/curriculum/note/add/",
            f"/admin/curriculum/note/{note.pk}/change/",
        ]

        forbidden_patterns = [
            r"\brecert\b",
            r"\brecert_badge\b",
            r"\blast_certified\b",
            r"\brecertification_interval_months\b",
            r"\brecertification\b",
        ]

        for url in urls_to_test:
            res = self.client.get(url)
            self.assertEqual(res.status_code, status.HTTP_200_OK, f"URL {url} failed with {res.status_code}")
            html_content = res.content.decode("utf-8").lower()
            for pattern in forbidden_patterns:
                matches = re.findall(pattern, html_content)
                self.assertEqual(
                    len(matches),
                    0,
                    f"Found forbidden pattern '{pattern}' in HTML of {url}",
                )

    def test_challenge_malicious_post_extra_recert_fields(self):
        """TC-CHALLENGE-M3-08: POST submission with legacy recert fields ignores them cleanly."""
        self.client.force_login(self.admin_user)

        post_data = {
            "code": "ADV-POST-01",
            "title": "Adversarial Injection Subject",
            "category": SubjectCategory.COURSE,
            "subcategory": "EASA PART-145",
            "description": "Attempting recert injection",
            "price": "299.00",
            "duration": "20 Hours",
            "status": SubjectStatus.ACTIVE,
            "icon": "Shield",
            # Malicious injected fields:
            "last_certified": "2026-01-01",
            "recertification_interval_months": "24",
            "recert_badge": "Compliant",
            # Management forms for inlines:
            "books-TOTAL_FORMS": "0",
            "books-INITIAL_FORMS": "0",
            "books-MIN_NUM_FORMS": "0",
            "books-MAX_NUM_FORMS": "1000",
            "notes-TOTAL_FORMS": "0",
            "notes-INITIAL_FORMS": "0",
            "notes-MIN_NUM_FORMS": "0",
            "notes-MAX_NUM_FORMS": "1000",
        }

        response = self.client.post("/admin/curriculum/subject/add/", post_data)
        # Should redirect on successful creation (302)
        self.assertEqual(response.status_code, status.HTTP_302_FOUND)

        # Verify subject was created but has zero recertification attributes
        subject = Subject.objects.get(code="ADV-POST-01")
        self.assertEqual(subject.title, "Adversarial Injection Subject")
        self.assertFalse(hasattr(subject, "last_certified"))
        self.assertFalse(hasattr(subject, "recertification_interval_months"))
        self.assertFalse(hasattr(subject, "recert_badge"))

    # =========================================================================
    # Group 3: Non-Staff User Permission Boundary & RBAC Probes
    # =========================================================================

    def test_challenge_anonymous_user_strictly_redirected(self):
        """TC-CHALLENGE-M3-09: Anonymous users accessing admin routes receive 302 redirect to login."""
        endpoints = [
            "/admin/curriculum/subject/",
            "/admin/curriculum/subject/add/",
            "/admin/curriculum/book/",
            "/admin/curriculum/note/",
        ]
        for ep in endpoints:
            res = self.client.get(ep)
            self.assertEqual(
                res.status_code,
                status.HTTP_302_FOUND,
                f"Anonymous user not redirected from {ep}: got {res.status_code}",
            )
            self.assertIn("/admin/login/", res.headers.get("Location", ""))

    def test_challenge_student_user_strictly_redirected(self):
        """TC-CHALLENGE-M3-10: Student user accessing admin routes is redirected to login."""
        self.client.force_login(self.student_user)
        subject = self.create_sample_subject(code="STU-PROBE-01")

        endpoints = [
            "/admin/curriculum/subject/",
            "/admin/curriculum/subject/add/",
            f"/admin/curriculum/subject/{subject.pk}/change/",
            f"/admin/curriculum/subject/{subject.pk}/delete/",
            "/admin/curriculum/book/",
            "/admin/curriculum/note/",
        ]
        for ep in endpoints:
            res = self.client.get(ep)
            self.assertEqual(
                res.status_code,
                status.HTTP_302_FOUND,
                f"Student user not redirected from {ep}: got {res.status_code}",
            )
            self.assertIn("/admin/login/", res.headers.get("Location", ""))

    def test_challenge_student_user_post_rejected(self):
        """TC-CHALLENGE-M3-11: Student user POST to admin add view is rejected and creates no records."""
        self.client.force_login(self.student_user)

        post_data = {
            "code": "STU-HACK-01",
            "title": "Unauthorized Subject",
            "category": SubjectCategory.COURSE,
            "price": "99.00",
            "status": SubjectStatus.ACTIVE,
        }

        res = self.client.post("/admin/curriculum/subject/add/", post_data)
        self.assertEqual(res.status_code, status.HTTP_302_FOUND)
        self.assertFalse(Subject.objects.filter(code="STU-HACK-01").exists())

    def test_challenge_inactive_staff_strictly_denied(self):
        """TC-CHALLENGE-M3-12: Inactive staff user (is_staff=True, is_active=False) denied admin access."""
        inactive_staff = User.objects.create_user(
            email="inactive.staff@trinityaviation.com",
            password="StaffPassword123!",
            full_name="Inactive Staff",
            role=UserRole.ADMIN,
            is_staff=True,
            is_active=False,
        )
        self.client.force_login(inactive_staff)

        res = self.client.get("/admin/curriculum/subject/")
        self.assertEqual(res.status_code, status.HTTP_302_FOUND)
        self.assertIn("/admin/login/", res.headers.get("Location", ""))

    def test_challenge_staff_without_curriculum_permission(self):
        """TC-CHALLENGE-M3-13: Staff user without specific model permissions receives 403 or empty admin."""
        regular_staff = User.objects.create_user(
            email="regular.staff@trinityaviation.com",
            password="StaffPassword123!",
            full_name="Regular Staff",
            role=UserRole.ADMIN,
            is_staff=True,
            is_superuser=False,
        )
        self.client.force_login(regular_staff)

        # Without app/model permissions, access to the subject changelist returns 403 Forbidden
        res = self.client.get("/admin/curriculum/subject/")
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    # =========================================================================
    # Group 4: SubjectAdmin Inline Formset Adversarial Probes
    # =========================================================================

    def test_challenge_subject_admin_inlines_configured(self):
        """TC-CHALLENGE-M3-14: SubjectAdmin inlines are BookInline and NoteInline with extra=0."""
        subject_admin = admin.site._registry[Subject]
        self.assertEqual(subject_admin.inlines, [BookInline, NoteInline])
        self.assertEqual(BookInline.extra, 0)
        self.assertEqual(NoteInline.extra, 0)

    def test_challenge_subject_add_with_inlines_atomic_creation(self):
        """TC-CHALLENGE-M3-15: POST creating Subject along with inline Books and Notes atomically."""
        self.client.force_login(self.admin_user)

        pdf_file1 = SimpleUploadedFile("manual1.pdf", b"%PDF-1.4 Book 1", content_type="application/pdf")
        pdf_file2 = SimpleUploadedFile("manual2.pdf", b"%PDF-1.4 Book 2", content_type="application/pdf")

        post_data = {
            "code": "INLINE-TEST-01",
            "title": "Course with Inlines",
            "category": SubjectCategory.COURSE,
            "subcategory": "EASA PART-145",
            "description": "Testing atomic inline creation",
            "price": "450.00",
            "duration": "30 Hours",
            "status": SubjectStatus.ACTIVE,
            "icon": "Plane",
            # Book inlines (2 books)
            "books-TOTAL_FORMS": "2",
            "books-INITIAL_FORMS": "0",
            "books-MIN_NUM_FORMS": "0",
            "books-MAX_NUM_FORMS": "1000",
            "books-0-title": "Inline Book 1",
            "books-0-format": "PDF (upload)",
            "books-0-file": pdf_file1,
            "books-0-file_name": "manual1.pdf",
            "books-0-file_size": "5.0 MB",
            "books-0-pages": "100",
            "books-1-title": "Inline Book 2",
            "books-1-format": "PDF (upload)",
            "books-1-file": pdf_file2,
            "books-1-file_name": "manual2.pdf",
            "books-1-file_size": "8.0 MB",
            "books-1-pages": "150",
            # Note inlines (2 notes)
            "notes-TOTAL_FORMS": "2",
            "notes-INITIAL_FORMS": "0",
            "notes-MIN_NUM_FORMS": "0",
            "notes-MAX_NUM_FORMS": "1000",
            "notes-0-order": "1",
            "notes-0-title": "Inline Note 1",
            "notes-0-read_time": "10 min",
            "notes-0-content": "First study note content",
            "notes-1-order": "2",
            "notes-1-title": "Inline Note 2",
            "notes-1-read_time": "20 min",
            "notes-1-content": "Second study note content",
        }

        res = self.client.post("/admin/curriculum/subject/add/", post_data)
        self.assertEqual(res.status_code, status.HTTP_302_FOUND)

        subject = Subject.objects.get(code="INLINE-TEST-01")
        self.assertEqual(subject.books.count(), 2)
        self.assertEqual(subject.notes.count(), 2)

        b1 = subject.books.get(title="Inline Book 1")
        self.assertEqual(b1.pages, 100)
        self.assertEqual(b1.file_name, "manual1.pdf")

        n1 = subject.notes.get(order=1)
        self.assertEqual(n1.title, "Inline Note 1")

    def test_challenge_subject_change_inline_deletion(self):
        """TC-CHALLENGE-M3-16: POST deleting an inline note via change view."""
        self.client.force_login(self.admin_user)
        subject = self.create_sample_subject(code="DEL-INLINE-01")
        note1 = self.create_sample_note(subject=subject, title="Keep Note", order=1)
        note2 = self.create_sample_note(subject=subject, title="Delete Note", order=2)

        post_data = {
            "code": "DEL-INLINE-01",
            "title": subject.title,
            "category": subject.category,
            "subcategory": subject.subcategory,
            "description": subject.description,
            "price": str(subject.price),
            "duration": subject.duration,
            "status": subject.status,
            "icon": subject.icon,
            # Book inlines (0)
            "books-TOTAL_FORMS": "0",
            "books-INITIAL_FORMS": "0",
            "books-MIN_NUM_FORMS": "0",
            "books-MAX_NUM_FORMS": "1000",
            # Note inlines (2 initial forms, delete form 1)
            "notes-TOTAL_FORMS": "2",
            "notes-INITIAL_FORMS": "2",
            "notes-MIN_NUM_FORMS": "0",
            "notes-MAX_NUM_FORMS": "1000",
            # Note 0 (keep)
            "notes-0-id": str(note1.pk),
            "notes-0-order": str(note1.order),
            "notes-0-title": note1.title,
            "notes-0-read_time": note1.read_time,
            "notes-0-content": note1.content,
            # Note 1 (delete)
            "notes-1-id": str(note2.pk),
            "notes-1-order": str(note2.order),
            "notes-1-title": note2.title,
            "notes-1-read_time": note2.read_time,
            "notes-1-content": note2.content,
            "notes-1-DELETE": "on",
        }

        res = self.client.post(f"/admin/curriculum/subject/{subject.pk}/change/", post_data)
        self.assertEqual(res.status_code, status.HTTP_302_FOUND)

        self.assertEqual(subject.notes.count(), 1)
        self.assertTrue(subject.notes.filter(title="Keep Note").exists())
        self.assertFalse(subject.notes.filter(title="Delete Note").exists())

    def test_challenge_atomic_rollback_on_invalid_inline(self):
        """TC-CHALLENGE-M3-17: Atomic rollback when inline formset fails validation."""
        self.client.force_login(self.admin_user)

        post_data = {
            "code": "ATOMIC-FAIL-01",
            "title": "Should Not Exist",
            "category": SubjectCategory.COURSE,
            "price": "100.00",
            "status": SubjectStatus.ACTIVE,
            # Invalid note inline (missing content, which is required)
            "books-TOTAL_FORMS": "0",
            "books-INITIAL_FORMS": "0",
            "books-MIN_NUM_FORMS": "0",
            "books-MAX_NUM_FORMS": "1000",
            "notes-TOTAL_FORMS": "1",
            "notes-INITIAL_FORMS": "0",
            "notes-MIN_NUM_FORMS": "0",
            "notes-MAX_NUM_FORMS": "1000",
            "notes-0-order": "1",
            "notes-0-title": "Note Without Content",
            "notes-0-read_time": "10 min",
            "notes-0-content": "",  # Empty content -> fails validation
        }

        res = self.client.post("/admin/curriculum/subject/add/", post_data)
        # Form should re-render with errors (200 OK)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        # Subject must NOT have been saved
        self.assertFalse(Subject.objects.filter(code="ATOMIC-FAIL-01").exists())

    # =========================================================================
    # Group 5: Search, Filter, & Parameter Injection Resilience Probes
    # =========================================================================

    def test_challenge_admin_changelist_search_special_chars(self):
        """TC-CHALLENGE-M3-18: Admin search with SQL wildcards, quotes, XSS payloads does not crash."""
        self.client.force_login(self.admin_user)
        self.create_sample_subject(code="SEARCH-01", title="Special Flight Search")

        search_payloads = [
            "%",
            "_",
            "'",
            '"',
            "'' OR 1=1 --",
            "<script>alert(1)</script>",
            "✈️🛩️",
            "\\\\",
        ]

        for model_name in ["subject", "book", "note"]:
            for payload in search_payloads:
                res = self.client.get(f"/admin/curriculum/{model_name}/", {"q": payload})
                self.assertEqual(
                    res.status_code,
                    status.HTTP_200_OK,
                    f"Search crashed for {model_name} with payload: {payload}",
                )

    def test_challenge_admin_changelist_filters_resilience(self):
        """TC-CHALLENGE-M3-19: Admin changelist filters handle invalid/unknown values gracefully."""
        self.client.force_login(self.admin_user)
        self.create_sample_subject(code="FILTER-01")

        filter_tests = [
            ("/admin/curriculum/subject/", {"category": "NON_EXISTENT_CAT"}),
            ("/admin/curriculum/subject/", {"status": "HACKED_STATUS"}),
            ("/admin/curriculum/book/", {"format": "INVALID_FORMAT"}),
            ("/admin/curriculum/book/", {"subject__category": "UNKNOWN"}),
            ("/admin/curriculum/note/", {"subject__category": "UNKNOWN"}),
        ]

        for path, params in filter_tests:
            res = self.client.get(path, params)
            self.assertEqual(
                res.status_code,
                status.HTTP_200_OK,
                f"Filter crashed on {path} with params {params}: got {res.status_code}",
            )

    def test_challenge_admin_ordering_resilience(self):
        """TC-CHALLENGE-M3-20: Admin changelist handles arbitrary/invalid ordering parameters gracefully."""
        self.client.force_login(self.admin_user)
        self.create_sample_subject(code="ORD-01")

        ordering_values = ["1", "-1", "999", "-999", "invalid", "0"]
        for val in ordering_values:
            res = self.client.get("/admin/curriculum/subject/", {"o": val})
            self.assertEqual(
                res.status_code,
                status.HTTP_200_OK,
                f"Ordering parameter {val} crashed admin: got {res.status_code}",
            )

    # =========================================================================
    # Group 6: Database Seeding (seed_curriculum) Adversarial & Stress Probes
    # =========================================================================

    def test_challenge_seed_curriculum_triple_run_invariance(self):
        """TC-CHALLENGE-M3-21: Running seed_curriculum 3 times consecutively maintains exact counts."""
        for run_idx in range(1, 4):
            out = StringIO()
            call_command("seed_curriculum", stdout=out)
            self.assertEqual(Subject.objects.count(), 24, f"Run {run_idx}: Subject count mismatch")
            self.assertEqual(Book.objects.count(), 25, f"Run {run_idx}: Book count mismatch")
            self.assertEqual(Note.objects.count(), 25, f"Run {run_idx}: Note count mismatch")

        # Verify zero duplicate codes
        dups = Subject.objects.values("code").annotate(c=Count("code")).filter(c__gt=1)
        self.assertEqual(dups.count(), 0)

    def test_challenge_seed_curriculum_clear_flag(self):
        """TC-CHALLENGE-M3-22: seed_curriculum --clear purges existing and rebuilds canonical set."""
        # First seed
        call_command("seed_curriculum", stdout=StringIO())
        self.assertEqual(Subject.objects.count(), 24)

        # Seed with --clear
        out = StringIO()
        call_command("seed_curriculum", clear=True, stdout=out)
        self.assertIn("Cleared existing curriculum records", out.getvalue())
        self.assertEqual(Subject.objects.count(), 24)
        self.assertEqual(Book.objects.count(), 25)
        self.assertEqual(Note.objects.count(), 25)

    def test_challenge_seed_curriculum_mutated_data_recovery(self):
        """TC-CHALLENGE-M3-23: Seeding repairs mutated subject titles and prices."""
        call_command("seed_curriculum", stdout=StringIO())

        # Deliberately mutate a course and a module
        Subject.objects.filter(code="EASA-SMS-HF").update(title="Corrupted Title", price=Decimal("1.00"))
        Subject.objects.filter(code="PART66-M01").update(title="Corrupted Math", price=Decimal("2.00"))

        # Re-run seed
        call_command("seed_curriculum", stdout=StringIO())

        # Verify restoration
        sms = Subject.objects.get(code="EASA-SMS-HF")
        self.assertEqual(sms.title, "Safety Management System + Human Factor (SMS + HF) Initial Course")
        self.assertEqual(sms.price, Decimal("349.00"))

        m01 = Subject.objects.get(code="PART66-M01")
        self.assertEqual(m01.title, "Module 1: Mathematics")
        self.assertEqual(m01.price, Decimal("199.00"))

    def test_challenge_seed_books_and_notes_data_integrity(self):
        """TC-CHALLENGE-M3-24: Validate complete metadata integrity of all 25 books and 25 notes."""
        call_command("seed_curriculum", stdout=StringIO())

        books = Book.objects.all()
        self.assertEqual(books.count(), 25)
        for b in books:
            self.assertTrue(len(b.title) > 0, f"Book {b.id} has empty title")
            self.assertEqual(b.format, "PDF (upload)")
            self.assertTrue(b.file_name.endswith(".pdf"), f"Book {b.file_name} missing .pdf")
            self.assertTrue(len(b.file_size) > 0, f"Book {b.title} missing file_size")
            self.assertGreater(b.pages, 0, f"Book {b.title} pages not positive")
            self.assertTrue(bool(b.file), f"Book {b.title} has no file attached")

        notes = Note.objects.all()
        self.assertEqual(notes.count(), 25)
        for n in notes:
            self.assertTrue(len(n.title) > 0, f"Note {n.id} has empty title")
            self.assertTrue(len(n.content) > 0, f"Note {n.title} has empty content")
            self.assertTrue(len(n.read_time) > 0, f"Note {n.title} has empty read_time")
            self.assertGreaterEqual(n.order, 1, f"Note {n.title} order not >= 1")

    def test_challenge_seed_zero_recert_fields_across_all_instances(self):
        """TC-CHALLENGE-M3-25: Exhaustive negative audit verifying zero recert fields across all seeded records."""
        call_command("seed_curriculum", stdout=StringIO())

        all_models = [Subject, Book, Note]
        forbidden_fields = [
            "last_certified",
            "recertification_interval_months",
            "recert_badge",
            "recertification_status",
            "recertIntervalMonths",
            "lastCertified",
        ]

        for model in all_models:
            # Check model field definitions on _meta
            field_names = [f.name for f in model._meta.get_fields()]
            for forbidden in forbidden_fields:
                self.assertNotIn(
                    forbidden.lower(),
                    [f.lower() for f in field_names],
                    f"Model {model.__name__} has forbidden field {forbidden}",
                )

            # Check individual instances
            for instance in model.objects.all():
                for forbidden in forbidden_fields:
                    self.assertFalse(
                        hasattr(instance, forbidden),
                        f"Instance of {model.__name__} has forbidden attribute {forbidden}",
                    )
