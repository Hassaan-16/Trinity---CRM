"""
Tier 5 Adversarial Empirical Challenge Suite 2: Admin & Data Integrity.
Tested by: challenger_m4_2 (Admin & Data Integrity Challenger)

Target Subsystems:
1. Django Admin Security & Decontamination (SubjectAdmin, BookAdmin, NoteAdmin).
2. Model Integrity & Edge Boundaries (Subject, Book, Note).
3. Seed Curriculum Command Stress Testing (Idempotency, Atomicity, --clear, Decontamination).
"""

import os
import re
from decimal import Decimal
from io import StringIO
from unittest.mock import patch

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import IntegrityError
from django.urls import reverse

from project.curriculum.admin import BookAdmin, BookInline, NoteAdmin, NoteInline, SubjectAdmin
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


class AdminSecurityAndDecontaminationTestCase(BaseCurriculumTestCase):
    """
    Adversarial probes targeting Django Admin security, RBAC access controls,
    inline formsets, changelist/changeform rendering, search/filter robustness,
    and absolute recertification decontamination.
    """

    def setUp(self):
        super().setUp()
        self.subject = self.create_sample_subject(code="ADM-TEST-01", title="Admin Test Subject")
        self.book = self.create_sample_book(self.subject, title="Admin Test Book")
        self.note = self.create_sample_note(self.subject, title="Admin Test Note")

        # Inactive staff user (for access control boundary probe)
        self.inactive_staff = User.objects.create_user(
            email="inactive.staff@trinityaviation.com",
            password="StaffPassword123!",
            full_name="Inactive Staff",
            role=UserRole.ADMIN,
            is_staff=True,
            is_active=False,
        )

        # Active non-admin staff user (e.g. staff without superuser)
        self.staff_user = User.objects.create_user(
            email="regular.staff@trinityaviation.com",
            password="StaffPassword123!",
            full_name="Regular Staff",
            role=UserRole.STUDENT,
            is_staff=True,
            is_superuser=False,
        )

    # -------------------------------------------------------------------------
    # 1. Admin Access Control & Denial Verification
    # -------------------------------------------------------------------------

    def test_anonymous_user_denied_admin_curriculum_views(self):
        """Anonymous user accessing admin views must be redirected to login."""
        self.client.logout()
        admin_urls = [
            reverse("admin:curriculum_subject_changelist"),
            reverse("admin:curriculum_subject_add"),
            reverse("admin:curriculum_subject_change", args=[self.subject.id]),
            reverse("admin:curriculum_book_changelist"),
            reverse("admin:curriculum_book_add"),
            reverse("admin:curriculum_book_change", args=[self.book.id]),
            reverse("admin:curriculum_note_changelist"),
            reverse("admin:curriculum_note_add"),
            reverse("admin:curriculum_note_change", args=[self.note.id]),
        ]
        for url in admin_urls:
            response = self.client.get(url)
            self.assertEqual(
                response.status_code,
                302,
                f"Anonymous user was not redirected for admin url: {url}",
            )
            self.assertIn("/admin/login/", response.url)

    def test_authenticated_non_staff_student_denied_admin_access(self):
        """Regular student user (is_staff=False) must be denied access to all admin views."""
        self.client.force_login(self.student_user)
        admin_urls = [
            reverse("admin:curriculum_subject_changelist"),
            reverse("admin:curriculum_subject_add"),
            reverse("admin:curriculum_subject_change", args=[self.subject.id]),
            reverse("admin:curriculum_book_changelist"),
            reverse("admin:curriculum_book_change", args=[self.book.id]),
            reverse("admin:curriculum_note_changelist"),
            reverse("admin:curriculum_note_change", args=[self.note.id]),
        ]
        for url in admin_urls:
            response = self.client.get(url)
            self.assertEqual(
                response.status_code,
                302,
                f"Non-staff student was not redirected from admin url: {url}",
            )
            self.assertIn("/admin/login/", response.url)

    def test_inactive_staff_user_denied_admin_access(self):
        """Inactive staff user (is_active=False) must be denied access to admin views."""
        self.client.force_login(self.inactive_staff)
        admin_urls = [
            reverse("admin:curriculum_subject_changelist"),
            reverse("admin:curriculum_book_changelist"),
            reverse("admin:curriculum_note_changelist"),
        ]
        for url in admin_urls:
            response = self.client.get(url)
            self.assertEqual(
                response.status_code,
                302,
                f"Inactive staff user was not redirected from admin url: {url}",
            )
            self.assertIn("/admin/login/", response.url)

    def test_staff_user_without_model_permissions_receives_403(self):
        """Staff user without explicit model permissions is denied access (403) to model changelists."""
        self.client.force_login(self.staff_user)
        for model_name in ["subject", "book", "note"]:
            url = reverse(f"admin:curriculum_{model_name}_changelist")
            response = self.client.get(url)
            self.assertEqual(
                response.status_code,
                403,
                f"Staff without permissions was unexpectedly allowed access to {model_name} changelist",
            )

    def test_admin_superuser_granted_admin_changelist_access(self):
        """Superuser admin is permitted to access all admin changelists."""
        self.client.force_login(self.admin_user)
        for model_name in ["subject", "book", "note"]:
            url = reverse(f"admin:curriculum_{model_name}_changelist")
            response = self.client.get(url)
            self.assertEqual(
                response.status_code,
                200,
                f"Superuser admin was denied access to {model_name} changelist",
            )

    def test_staff_user_with_explicit_model_permissions_granted_access(self):
        """Staff user with explicit view permissions can view changelists."""
        from django.contrib.auth.models import Permission

        staff_with_perms = User.objects.create_user(
            email="staff.perms@trinityaviation.com",
            password="PermsPassword123!",
            full_name="Staff With Perms",
            role=UserRole.STUDENT,
            is_staff=True,
            is_superuser=False,
        )
        for model_name in ["subject", "book", "note"]:
            perm = Permission.objects.get(codename=f"view_{model_name}", content_type__app_label="curriculum")
            staff_with_perms.user_permissions.add(perm)

        self.client.force_login(staff_with_perms)
        for model_name in ["subject", "book", "note"]:
            url = reverse(f"admin:curriculum_{model_name}_changelist")
            response = self.client.get(url)
            self.assertEqual(
                response.status_code,
                200,
                f"Staff with view permission was denied access to {model_name} changelist",
            )

    # -------------------------------------------------------------------------
    # 2. Strict Decontamination Probing across Admin Metadata & HTML Outputs
    # -------------------------------------------------------------------------

    def test_admin_classes_zero_recertification_metadata(self):
        """
        Verify SubjectAdmin, BookAdmin, NoteAdmin and inlines contain zero recertification
        fields, columns, filters, search fields, or attributes.
        """
        forbidden_terms = ["recert", "last_certified", "interval_months", "recertification", "recert_interval"]
        admin_classes = [SubjectAdmin, BookAdmin, NoteAdmin, BookInline, NoteInline]

        for cls in admin_classes:
            cls_name = cls.__name__
            for attr in ["fields", "list_display", "list_filter", "search_fields", "readonly_fields"]:
                val = getattr(cls, attr, None)
                if val:
                    for item in val:
                        item_str = str(item).lower()
                        for term in forbidden_terms:
                            self.assertNotIn(
                                term,
                                item_str,
                                f"Forbidden recertification term '{term}' in {cls_name}.{attr}: {item}",
                            )

    def test_admin_rendered_html_zero_recertification_traces(self):
        """
        Verify rendered changelist and changeform HTML pages contain zero recertification
        headers, table cells, form labels, or input fields.
        """
        self.client.force_login(self.admin_user)
        test_urls = [
            reverse("admin:curriculum_subject_changelist"),
            reverse("admin:curriculum_subject_change", args=[self.subject.id]),
            reverse("admin:curriculum_book_changelist"),
            reverse("admin:curriculum_book_change", args=[self.book.id]),
            reverse("admin:curriculum_note_changelist"),
            reverse("admin:curriculum_note_change", args=[self.note.id]),
        ]

        forbidden_patterns = [
            re.compile(r"recert", re.IGNORECASE),
            re.compile(r"last[-_ ]certified", re.IGNORECASE),
            re.compile(r"recertification", re.IGNORECASE),
        ]

        for url in test_urls:
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200, f"Failed GET for {url}")
            content = response.content.decode("utf-8")
            for pattern in forbidden_patterns:
                matches = pattern.findall(content)
                self.assertEqual(
                    len(matches),
                    0,
                    f"Forbidden recertification string found in {url}: {matches}",
                )

    # -------------------------------------------------------------------------
    # 3. Admin Form Validation & Inline Formsets CRUD
    # -------------------------------------------------------------------------

    def test_subject_admin_inline_formsets_rendered(self):
        """Verify BookInline and NoteInline are properly attached and rendered in Subject changeform."""
        self.client.force_login(self.admin_user)
        url = reverse("admin:curriculum_subject_change", args=[self.subject.id])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

        # Assert inline formset prefixes are in response HTML
        content = response.content.decode("utf-8")
        self.assertIn('id="books-group"', content)
        self.assertIn('id="notes-group"', content)
        self.assertIn(self.book.title, content)
        self.assertIn(self.note.title, content)

    def test_admin_create_subject_with_invalid_data_rejected(self):
        """Admin POST to add Subject with missing required fields or duplicate code is rejected."""
        self.client.force_login(self.admin_user)
        url = reverse("admin:curriculum_subject_add")

        # Missing title and category
        post_data = {
            "code": "NEW-FAIL-01",
            "title": "",
            "category": "",
            "price": "100.00",
            "duration": "10 Hours",
            "status": "Active",
            "icon": "BookOpen",
            # Book inline management form
            "books-TOTAL_FORMS": "0",
            "books-INITIAL_FORMS": "0",
            "books-MIN_NUM_FORMS": "0",
            "books-MAX_NUM_FORMS": "1000",
            # Note inline management form
            "notes-TOTAL_FORMS": "0",
            "notes-INITIAL_FORMS": "0",
            "notes-MIN_NUM_FORMS": "0",
            "notes-MAX_NUM_FORMS": "1000",
        }
        response = self.client.post(url, post_data)
        self.assertEqual(response.status_code, 200)  # Re-renders form with errors
        self.assertFalse(Subject.objects.filter(code="NEW-FAIL-01").exists())

        # Duplicate code
        post_data["title"] = "Duplicate Code Subject"
        post_data["category"] = "course"
        post_data["code"] = self.subject.code  # existing code
        response = self.client.post(url, post_data)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Subject with this Code already exists")

    def test_admin_create_subject_with_inline_book_and_note(self):
        """Admin successfully creates a Subject along with inline Book and Note in one atomic POST."""
        self.client.force_login(self.admin_user)
        url = reverse("admin:curriculum_subject_add")

        post_data = {
            "code": "EASA-ATOMIC-01",
            "title": "Atomic Creation Subject",
            "category": "course",
            "subcategory": "EASA PART-145 & PART-M",
            "description": "Full atomic payload test.",
            "price": "299.00",
            "duration": "20 Hours",
            "status": "Active",
            "icon": "Plane",
            # Book inline
            "books-TOTAL_FORMS": "1",
            "books-INITIAL_FORMS": "0",
            "books-MIN_NUM_FORMS": "0",
            "books-MAX_NUM_FORMS": "1000",
            "books-0-title": "Inline Atomic Book",
            "books-0-format": "PDF (upload)",
            "books-0-file_name": "atomic_book.pdf",
            "books-0-file_size": "10 MB",
            "books-0-pages": "120",
            # Note inline
            "notes-TOTAL_FORMS": "1",
            "notes-INITIAL_FORMS": "0",
            "notes-MIN_NUM_FORMS": "0",
            "notes-MAX_NUM_FORMS": "1000",
            "notes-0-order": "1",
            "notes-0-title": "Inline Atomic Note",
            "notes-0-read_time": "10 min",
            "notes-0-content": "Inline atomic note content body.",
        }

        response = self.client.post(url, post_data)
        self.assertEqual(response.status_code, 302)  # Redirects to changelist on success

        created_subject = Subject.objects.get(code="EASA-ATOMIC-01")
        self.assertEqual(created_subject.books.count(), 1)
        self.assertEqual(created_subject.books.first().title, "Inline Atomic Book")
        self.assertEqual(created_subject.notes.count(), 1)
        self.assertEqual(created_subject.notes.first().title, "Inline Atomic Note")

    # -------------------------------------------------------------------------
    # 4. Search and List Filter Parameter Robustness
    # -------------------------------------------------------------------------

    def test_admin_search_parameter_adversarial_inputs(self):
        """
        Probe admin changelists with special characters, wildcards, and injection payloads.
        Admin views must handle them gracefully without 500 errors.
        """
        self.client.force_login(self.admin_user)
        probes = [
            "%",
            "_",
            "' OR '1'='1",
            "'; DROP TABLE curriculum_subject; --",
            "<script>alert('xss')</script>",
            "NonExistentSearchTarget99999",
            "ADM-TEST",
        ]

        for probe in probes:
            # Subject changelist search
            res = self.client.get(reverse("admin:curriculum_subject_changelist"), {"q": probe})
            self.assertEqual(res.status_code, 200, f"Subject search failed on query: {probe}")

            # Book changelist search
            res = self.client.get(reverse("admin:curriculum_book_changelist"), {"q": probe})
            self.assertEqual(res.status_code, 200, f"Book search failed on query: {probe}")

            # Note changelist search
            res = self.client.get(reverse("admin:curriculum_note_changelist"), {"q": probe})
            self.assertEqual(res.status_code, 200, f"Note search failed on query: {probe}")

    def test_admin_list_filter_invalid_parameters(self):
        """Ensure invalid or malicious filter query params do not trigger unhandled 500s."""
        self.client.force_login(self.admin_user)

        res = self.client.get(
            reverse("admin:curriculum_subject_changelist"),
            {"category": "non_existent_category", "status": "malicious'--"},
        )
        self.assertEqual(res.status_code, 200)

        res = self.client.get(
            reverse("admin:curriculum_book_changelist"),
            {"format": "invalid_format", "subject__category": "invalid_cat"},
        )
        self.assertEqual(res.status_code, 200)

        res = self.client.get(
            reverse("admin:curriculum_note_changelist"),
            {"subject__category": "invalid_cat"},
        )
        self.assertEqual(res.status_code, 200)


class ModelIntegrityAndEdgeBoundariesTestCase(BaseCurriculumTestCase):
    """
    Adversarial probes targeting database model constraints, string boundaries,
    decimal limits, case behavior, and cascade deletion invariants.
    """

    def setUp(self):
        super().setUp()
        self.subject_a = self.create_sample_subject(code="CAS-SUB-A", title="Cascade Subject A")
        self.book_a1 = self.create_sample_book(self.subject_a, title="Book A1")
        self.book_a2 = self.create_sample_book(self.subject_a, title="Book A2")
        self.note_a1 = self.create_sample_note(self.subject_a, title="Note A1", order=1)
        self.note_a2 = self.create_sample_note(self.subject_a, title="Note A2", order=2)

        self.subject_b = self.create_sample_subject(code="CAS-SUB-B", title="Cascade Subject B")
        self.book_b1 = self.create_sample_book(self.subject_b, title="Book B1")
        self.note_b1 = self.create_sample_note(self.subject_b, title="Note B1", order=1)

    # -------------------------------------------------------------------------
    # 1. Subject Boundary & Constraint Probing
    # -------------------------------------------------------------------------

    def test_subject_code_exact_uniqueness_enforced(self):
        """Duplicate subject code must raise IntegrityError at DB level."""
        with self.assertRaises(IntegrityError):
            Subject.objects.create(
                code="CAS-SUB-A",  # already exists
                title="Duplicate Code Subject",
                category=SubjectCategory.COURSE,
            )

    def test_subject_string_max_length_boundaries(self):
        """Verify max_length limits on code (50), title (255), subcategory (100), duration (50), icon (50)."""
        # Exactly at boundary: valid
        subj = Subject(
            code="C" * 50,
            title="T" * 255,
            category=SubjectCategory.COURSE,
            subcategory="S" * 100,
            duration="D" * 50,
            icon="I" * 50,
        )
        subj.full_clean()
        subj.save()
        self.assertTrue(Subject.objects.filter(code="C" * 50).exists())

        # Exceeding code max_length (51): invalid
        subj_bad_code = Subject(
            code="C" * 51,
            title="Valid Title",
            category=SubjectCategory.COURSE,
        )
        with self.assertRaises(ValidationError) as cm:
            subj_bad_code.full_clean()
        self.assertIn("code", cm.exception.message_dict)

        # Exceeding title max_length (256): invalid
        subj_bad_title = Subject(
            code="VALID-CODE-01",
            title="T" * 256,
            category=SubjectCategory.COURSE,
        )
        with self.assertRaises(ValidationError) as cm:
            subj_bad_title.full_clean()
        self.assertIn("title", cm.exception.message_dict)

        # Exceeding subcategory max_length (101): invalid
        subj_bad_subcat = Subject(
            code="VALID-CODE-02",
            title="Valid Title",
            category=SubjectCategory.COURSE,
            subcategory="S" * 101,
        )
        with self.assertRaises(ValidationError) as cm:
            subj_bad_subcat.full_clean()
        self.assertIn("subcategory", cm.exception.message_dict)

    def test_subject_category_and_status_invalid_choices(self):
        """Passing non-choice values to category or status raises ValidationError on full_clean()."""
        subj = Subject(
            code="CHOICE-BAD-01",
            title="Choice Test",
            category="unauthorized_category",
            status=SubjectStatus.ACTIVE,
        )
        with self.assertRaises(ValidationError) as cm:
            subj.full_clean()
        self.assertIn("category", cm.exception.message_dict)

        subj.category = SubjectCategory.COURSE
        subj.status = "UnauthorizedStatus"
        with self.assertRaises(ValidationError) as cm:
            subj.full_clean()
        self.assertIn("status", cm.exception.message_dict)

    def test_subject_price_decimal_boundaries(self):
        """Verify price field validation: max_digits=10, decimal_places=2, zero price."""
        # 0.00 is valid
        subj_zero = Subject(
            code="PRICE-ZERO",
            title="Zero Price Subject",
            category=SubjectCategory.COURSE,
            price=Decimal("0.00"),
        )
        subj_zero.full_clean()
        subj_zero.save()
        self.assertEqual(subj_zero.price, Decimal("0.00"))

        # Max valid price (8 digits integer + 2 digits decimal = 10 digits total)
        subj_max = Subject(
            code="PRICE-MAX",
            title="Max Price Subject",
            category=SubjectCategory.COURSE,
            price=Decimal("99999999.99"),
        )
        subj_max.full_clean()
        subj_max.save()
        self.assertEqual(subj_max.price, Decimal("99999999.99"))

        # Exceeding max_digits (9 digits integer + 2 decimals = 11 digits)
        subj_overflow = Subject(
            code="PRICE-OVER",
            title="Overflow Price Subject",
            category=SubjectCategory.COURSE,
            price=Decimal("100000000.00"),
        )
        with self.assertRaises(ValidationError) as cm:
            subj_overflow.full_clean()
        self.assertIn("price", cm.exception.message_dict)

        # Exceeding decimal_places (3 decimal places)
        subj_dec_places = Subject(
            code="PRICE-DEC",
            title="Dec Places Subject",
            category=SubjectCategory.COURSE,
            price=Decimal("199.999"),
        )
        with self.assertRaises(ValidationError) as cm:
            subj_dec_places.full_clean()
        self.assertIn("price", cm.exception.message_dict)

    # -------------------------------------------------------------------------
    # 2. Book Boundary & Integrity Probing
    # -------------------------------------------------------------------------

    def test_book_pages_boundaries(self):
        """Pages is PositiveIntegerField: 0 is valid, large numbers valid, negative rejected."""
        # 0 pages valid
        b0 = Book(subject=self.subject_a, title="0 Page Book", pages=0)
        b0.full_clean()
        b0.save()
        self.assertEqual(b0.pages, 0)

        # 50,000 pages valid
        b_large = Book(subject=self.subject_a, title="Large Book", pages=50000)
        b_large.full_clean()
        b_large.save()
        self.assertEqual(b_large.pages, 50000)

        # Negative pages rejected by PositiveIntegerField
        b_neg = Book(subject=self.subject_a, title="Negative Pages Book", pages=-1)
        with self.assertRaises(ValidationError) as cm:
            b_neg.full_clean()
        self.assertIn("pages", cm.exception.message_dict)

    def test_book_file_nullable_and_file_format_strings(self):
        """Book file can be null/blank; format, file_name, file_size strings conform to limits."""
        book_no_file = Book(
            subject=self.subject_a,
            title="No File Book",
            format="PDF (upload)",
            file=None,
            file_name="",
            file_size="",
            pages=10,
        )
        book_no_file.full_clean()
        book_no_file.save()
        self.assertIsNone(book_no_file.file.name)

        # Max length boundaries: format (50), file_name (255), file_size (50)
        book_max = Book(
            subject=self.subject_a,
            title="Max Length Book",
            format="F" * 50,
            file_name="N" * 255,
            file_size="S" * 50,
        )
        book_max.full_clean()
        book_max.save()

        # Exceeding format (51 chars)
        book_bad_fmt = Book(
            subject=self.subject_a,
            title="Bad Fmt Book",
            format="F" * 51,
        )
        with self.assertRaises(ValidationError) as cm:
            book_bad_fmt.full_clean()
        self.assertIn("format", cm.exception.message_dict)

    # -------------------------------------------------------------------------
    # 3. Note Boundary & Ordering Probing
    # -------------------------------------------------------------------------

    def test_note_order_boundaries_and_ordering(self):
        """Note order is PositiveIntegerField: negative rejected, default 0, ordered properly."""
        note_neg = Note(
            subject=self.subject_a,
            title="Negative Order Note",
            content="Content",
            order=-1,
        )
        with self.assertRaises(ValidationError) as cm:
            note_neg.full_clean()
        self.assertIn("order", cm.exception.message_dict)

        # Verify ordering: Note.Meta.ordering = ["order", "created_at"]
        subj = self.create_sample_subject(code="NOTE-ORD-01")
        n3 = Note.objects.create(subject=subj, title="Note 3rd", content="C", order=30)
        n1 = Note.objects.create(subject=subj, title="Note 1st", content="A", order=10)
        n2 = Note.objects.create(subject=subj, title="Note 2nd", content="B", order=20)

        ordered_notes = list(subj.notes.all())
        self.assertEqual(ordered_notes, [n1, n2, n3])

    def test_note_large_content_integrity(self):
        """Note content supports large text (e.g. 50,000 characters) without data loss or truncation."""
        large_body = "Aviation Engineering Revision Content. " * 1500  # ~58,500 chars
        note = Note.objects.create(
            subject=self.subject_a,
            title="Large Revision Note",
            content=large_body,
            order=99,
        )
        fresh_note = Note.objects.get(id=note.id)
        self.assertEqual(fresh_note.content, large_body)
        self.assertEqual(len(fresh_note.content), len(large_body))

    # -------------------------------------------------------------------------
    # 4. Cascade Deletion Invariants & Isolation
    # -------------------------------------------------------------------------

    def test_cascade_delete_subject_removes_dependent_books_and_notes(self):
        """
        Deleting Subject A must cascade to delete all its Books and Notes,
        while Subject B and its Books and Notes remain completely intact.
        """
        self.assertEqual(Subject.objects.count(), 2)
        self.assertEqual(Book.objects.count(), 3)
        self.assertEqual(Note.objects.count(), 3)

        book_a1_id = self.book_a1.id
        book_a2_id = self.book_a2.id
        note_a1_id = self.note_a1.id
        note_a2_id = self.note_a2.id
        book_b1_id = self.book_b1.id
        note_b1_id = self.note_b1.id

        # Delete Subject A
        self.subject_a.delete()

        # Subject A and its children are deleted
        self.assertFalse(Subject.objects.filter(code="CAS-SUB-A").exists())
        self.assertFalse(Book.objects.filter(id__in=[book_a1_id, book_a2_id]).exists())
        self.assertFalse(Note.objects.filter(id__in=[note_a1_id, note_a2_id]).exists())

        # Subject B and its children remain intact
        self.assertTrue(Subject.objects.filter(code="CAS-SUB-B").exists())
        self.assertTrue(Book.objects.filter(id=book_b1_id).exists())
        self.assertTrue(Note.objects.filter(id=note_b1_id).exists())
        self.assertEqual(self.subject_b.books.count(), 1)
        self.assertEqual(self.subject_b.notes.count(), 1)

    def test_delete_child_book_or_note_does_not_delete_parent_subject(self):
        """Deleting a child Book or Note does NOT delete the parent Subject or sibling entities."""
        self.book_a1.delete()
        self.assertTrue(Subject.objects.filter(id=self.subject_a.id).exists())
        self.assertTrue(Book.objects.filter(id=self.book_a2.id).exists())
        self.assertEqual(self.subject_a.books.count(), 1)

        self.note_a1.delete()
        self.assertTrue(Subject.objects.filter(id=self.subject_a.id).exists())
        self.assertTrue(Note.objects.filter(id=self.note_a2.id).exists())
        self.assertEqual(self.subject_a.notes.count(), 1)


class SeedCurriculumStressTestCase(BaseCurriculumTestCase):
    """
    Adversarial stress harness for seed_curriculum management command:
    - Multiple consecutive runs & strict count invariants
    - Zero orphaned files across runs
    - Atomic transactional rollback on simulated failure
    - Atomicity of --clear on simulated crash
    - Decontamination across all seeded models and payloads
    """

    def test_seed_consecutive_runs_idempotent_invariants(self):
        """
        Stress test: Execute seed_curriculum 3 consecutive times.
        Verify invariant counts: exactly 24 subjects, 25 books, 25 notes.
        Verify no duplicate records or corrupted relationships.
        """
        for iteration in range(1, 4):
            out = StringIO()
            call_command("seed_curriculum", stdout=out)
            self.assertEqual(
                Subject.objects.count(),
                24,
                f"Iteration {iteration}: Subject count drifted to {Subject.objects.count()}",
            )
            self.assertEqual(
                Subject.objects.filter(category=SubjectCategory.COURSE).count(),
                6,
                f"Iteration {iteration}: Course count drifted",
            )
            self.assertEqual(
                Subject.objects.filter(category=SubjectCategory.MODULE).count(),
                18,
                f"Iteration {iteration}: Module count drifted",
            )
            self.assertEqual(
                Book.objects.count(),
                25,
                f"Iteration {iteration}: Book count drifted to {Book.objects.count()}",
            )
            self.assertEqual(
                Note.objects.count(),
                25,
                f"Iteration {iteration}: Note count drifted to {Note.objects.count()}",
            )

    def test_seed_transactional_atomicity_on_subject_error(self):
        """
        Simulate an unhandled database exception during subject creation midway through seeding.
        Verify entire transaction rolls back cleanly, leaving 0 records in database.
        """
        # Ensure database is clean initially
        Subject.objects.all().delete()
        self.assertEqual(Subject.objects.count(), 0)

        original_update_or_create = Subject.objects.update_or_create
        call_counter = {"count": 0}

        def crash_on_5th_subject(**kwargs):
            call_counter["count"] += 1
            if call_counter["count"] == 5:
                raise IntegrityError("Simulated catastrophic DB constraint violation during seeding")
            return original_update_or_create(**kwargs)

        with patch.object(Subject.objects, "update_or_create", side_effect=crash_on_5th_subject):
            with self.assertRaises(IntegrityError):
                call_command("seed_curriculum", stdout=StringIO())

        # Assert clean rollback: 0 subjects, 0 books, 0 notes
        self.assertEqual(
            Subject.objects.count(),
            0,
            f"Atomic rollback failed: {Subject.objects.count()} partial subjects remain in DB",
        )
        self.assertEqual(
            Book.objects.count(),
            0,
            f"Atomic rollback failed: {Book.objects.count()} partial books remain in DB",
        )
        self.assertEqual(
            Note.objects.count(),
            0,
            f"Atomic rollback failed: {Note.objects.count()} partial notes remain in DB",
        )

    def test_seed_transactional_atomicity_on_book_error(self):
        """
        Simulate an unhandled error during book creation midway through seeding.
        Verify entire transaction rolls back cleanly, leaving 0 records.
        """
        Subject.objects.all().delete()

        original_book_update_or_create = Book.objects.update_or_create

        def crash_on_first_book(**kwargs):
            raise RuntimeError("Simulated Book storage disk full exception")

        with patch.object(Book.objects, "update_or_create", side_effect=crash_on_first_book):
            with self.assertRaises(RuntimeError):
                call_command("seed_curriculum", stdout=StringIO())

        self.assertEqual(Subject.objects.count(), 0)
        self.assertEqual(Book.objects.count(), 0)
        self.assertEqual(Note.objects.count(), 0)

    def test_seed_clear_flag_functionality(self):
        """
        Verify that `seed_curriculum --clear` deletes pre-existing non-seed records
        and seeds the fresh 24 subjects, 25 books, 25 notes.
        """
        # Pre-seed a dummy custom subject
        dummy_subject = Subject.objects.create(
            code="DUMMY-LEGACY-01",
            title="Legacy Custom Subject",
            category=SubjectCategory.COURSE,
        )
        self.create_sample_book(dummy_subject, title="Legacy Book")
        self.create_sample_note(dummy_subject, title="Legacy Note")

        self.assertEqual(Subject.objects.count(), 1)
        self.assertEqual(Book.objects.count(), 1)
        self.assertEqual(Note.objects.count(), 1)

        # Run seed with clear=True
        call_command("seed_curriculum", clear=True, stdout=StringIO())

        # Assert legacy dummy subject was removed
        self.assertFalse(Subject.objects.filter(code="DUMMY-LEGACY-01").exists())

        # Invariant counts
        self.assertEqual(Subject.objects.count(), 24)
        self.assertEqual(Book.objects.count(), 25)
        self.assertEqual(Note.objects.count(), 25)

    def test_seed_clear_atomic_rollback_on_failure(self):
        """
        If `seed_curriculum --clear` fails midway through seeding,
        the transaction rollback should restore the database to its pre-command state!
        """
        # Pre-populate database with an existing subject
        pre_existing = Subject.objects.create(
            code="PRE-EXIST-01",
            title="Pre-Existing Uncorrupted Subject",
            category=SubjectCategory.COURSE,
        )

        original_subject_update_or_create = Subject.objects.update_or_create

        def crash_immediately(**kwargs):
            raise RuntimeError("Crash immediately after clear")

        with patch.object(Subject.objects, "update_or_create", side_effect=crash_immediately):
            with self.assertRaises(RuntimeError):
                call_command("seed_curriculum", clear=True, stdout=StringIO())

        # The pre-existing subject must NOT have been wiped because the entire command is atomic!
        self.assertTrue(
            Subject.objects.filter(code="PRE-EXIST-01").exists(),
            "Atomicity failure: Pre-existing records were wiped when --clear crashed!",
        )

    def test_seed_dataset_strict_decontamination(self):
        """
        Verify every single seeded Subject, Book, Note in database contains zero
        recertification fields or text references.
        """
        call_command("seed_curriculum", stdout=StringIO())

        forbidden_attributes = ["last_certified", "recertification_interval_months", "recertification"]
        forbidden_regex = re.compile(r"\b(recertification|recert|re-cert)\b", re.IGNORECASE)

        for subj in Subject.objects.all():
            for attr in forbidden_attributes:
                self.assertFalse(hasattr(subj, attr), f"Subject has forbidden attribute {attr}")
            self.assertIsNone(forbidden_regex.search(subj.description))
            self.assertIsNone(forbidden_regex.search(subj.title))
            self.assertIsNone(forbidden_regex.search(subj.subcategory))

        for book in Book.objects.all():
            for attr in forbidden_attributes:
                self.assertFalse(hasattr(book, attr), f"Book has forbidden attribute {attr}")
            self.assertIsNone(forbidden_regex.search(book.title))

        for note in Note.objects.all():
            for attr in forbidden_attributes:
                self.assertFalse(hasattr(note, attr), f"Note has forbidden attribute {attr}")
            self.assertIsNone(forbidden_regex.search(note.title))
            self.assertIsNone(forbidden_regex.search(note.content))
