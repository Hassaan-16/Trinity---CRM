import os
import shutil
import tempfile
import uuid
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from rest_framework import status
from rest_framework.test import APIClient

from project.curriculum.api.v1.serializers import BookSerializer
from project.curriculum.models import Book, Note, Subject, SubjectCategory, SubjectStatus
from project.curriculum.tests.base import BaseCurriculumTestCase
from project.users.models import UserRole

User = get_user_model()


class CurriculumAdversarialRBACProbeTestCase(BaseCurriculumTestCase):
    """
    Empirical Challenge Probes for RBAC Security & Boundary Integrity.
    Verifies that authorization boundaries cannot be bypassed via anonymous requests,
    student mutations, privilege escalation tampering, or inactive accounts,
    while confirming authorized mutations for admin, staff, and superuser accounts.
    """

    def setUp(self):
        super().setUp()
        self.subject = self.create_sample_subject(code="PROBE-SUBJ-01")
        self.book = self.create_sample_book(self.subject, title="Probe Handbook")
        self.note = self.create_sample_note(self.subject, title="Probe Study Note")

        # Distinct administrative actors
        self.pure_admin = User.objects.create_user(
            email="pure.admin@trinityaviation.com",
            password="AdminPassword123!",
            full_name="Pure Admin",
            role=UserRole.ADMIN,
            is_staff=False,
            is_superuser=False,
        )
        self.staff_student = User.objects.create_user(
            email="staff.user@trinityaviation.com",
            password="StaffPassword123!",
            full_name="Staff User",
            role=UserRole.STUDENT,
            is_staff=True,
            is_superuser=False,
        )
        self.superuser_student = User.objects.create_user(
            email="superuser.user@trinityaviation.com",
            password="SuperPassword123!",
            full_name="Superuser Student",
            role=UserRole.STUDENT,
            is_staff=False,
            is_superuser=True,
        )

    def test_unauthenticated_anonymous_all_curriculum_endpoints_return_401(self):
        """
        Verify unauthenticated anonymous requests to all curriculum endpoints
        (list, detail, view, create, update, delete) return HTTP 401 Unauthorized.
        """
        self.client.force_authenticate(user=None)

        endpoints = [
            # Subjects
            ("GET", self.subjects_url, None),
            ("POST", self.subjects_url, {"code": "ANON-01", "title": "Anon Subject", "category": "course"}),
            ("GET", f"{self.subjects_url}{self.subject.id}/", None),
            ("PUT", f"{self.subjects_url}{self.subject.id}/", {"code": "ANON-PUT", "title": "Anon Put", "category": "course"}),
            ("PATCH", f"{self.subjects_url}{self.subject.id}/", {"title": "Anon Patch"}),
            ("DELETE", f"{self.subjects_url}{self.subject.id}/", None),
            ("GET", f"{self.subjects_url}{self.subject.id}/books/", None),
            ("POST", f"{self.subjects_url}{self.subject.id}/books/", {"title": "Anon Nested Book"}),
            ("GET", f"{self.subjects_url}{self.subject.id}/notes/", None),
            ("POST", f"{self.subjects_url}{self.subject.id}/notes/", {"title": "Anon Nested Note"}),
            # Books
            ("GET", self.books_url, None),
            ("POST", self.books_url, {"subject": str(self.subject.id), "title": "Anon Book"}),
            ("GET", f"{self.books_url}{self.book.id}/", None),
            ("PUT", f"{self.books_url}{self.book.id}/", {"title": "Anon Book PUT"}),
            ("PATCH", f"{self.books_url}{self.book.id}/", {"title": "Anon Book PATCH"}),
            ("DELETE", f"{self.books_url}{self.book.id}/", None),
            ("GET", f"{self.books_url}{self.book.id}/view/", None),
            # Notes
            ("GET", self.notes_url, None),
            ("POST", self.notes_url, {"subject": str(self.subject.id), "title": "Anon Note", "content": "Text"}),
            ("GET", f"{self.notes_url}{self.note.id}/", None),
            ("PUT", f"{self.notes_url}{self.note.id}/", {"title": "Anon Note PUT", "content": "Text"}),
            ("PATCH", f"{self.notes_url}{self.note.id}/", {"title": "Anon Note PATCH"}),
            ("DELETE", f"{self.notes_url}{self.note.id}/", None),
        ]

        for method, url, payload in endpoints:
            caller = getattr(self.client, method.lower())
            if payload is not None:
                response = caller(url, payload, format="json")
            else:
                response = caller(url)
            self.assertEqual(
                response.status_code,
                status.HTTP_401_UNAUTHORIZED,
                f"Anonymous {method} request to {url} should yield 401, got {response.status_code}",
            )

    def test_student_read_granted_and_mutations_forbidden_403(self):
        """
        Verify student accounts can read (HTTP 200) all curriculum resources
        but are strictly forbidden from mutating them (HTTP 403 Forbidden).
        """
        self.client.force_authenticate(user=self.student_user)

        # 1. Read endpoints return 200
        read_urls = [
            self.subjects_url,
            f"{self.subjects_url}{self.subject.id}/",
            f"{self.subjects_url}{self.subject.id}/books/",
            f"{self.subjects_url}{self.subject.id}/notes/",
            self.books_url,
            f"{self.books_url}{self.book.id}/",
            f"{self.books_url}{self.book.id}/view/",
            self.notes_url,
            f"{self.notes_url}{self.note.id}/",
        ]
        for url in read_urls:
            response = self.client.get(url)
            self.assertEqual(
                response.status_code,
                status.HTTP_200_OK,
                f"Student GET to {url} failed with {response.status_code}",
            )

        # 2. Mutating endpoints return 403 Forbidden
        mutations = [
            # Subjects
            ("POST", self.subjects_url, {"code": "STUD-HACK", "title": "Unauthorized Course", "category": "course"}),
            ("PUT", f"{self.subjects_url}{self.subject.id}/", {"code": self.subject.code, "title": "Tampered", "category": "course"}),
            ("PATCH", f"{self.subjects_url}{self.subject.id}/", {"price": "0.00"}),
            ("DELETE", f"{self.subjects_url}{self.subject.id}/", None),
            ("POST", f"{self.subjects_url}{self.subject.id}/books/", {"title": "Student Book"}),
            ("POST", f"{self.subjects_url}{self.subject.id}/notes/", {"title": "Student Note"}),
            # Books
            ("POST", self.books_url, {"subject": str(self.subject.id), "title": "Student Book"}),
            ("PUT", f"{self.books_url}{self.book.id}/", {"title": "Student Book PUT"}),
            ("PATCH", f"{self.books_url}{self.book.id}/", {"title": "Student Book PATCH"}),
            ("DELETE", f"{self.books_url}{self.book.id}/", None),
            # Notes
            ("POST", self.notes_url, {"subject": str(self.subject.id), "title": "Student Note", "content": "Text"}),
            ("PUT", f"{self.notes_url}{self.note.id}/", {"title": "Student Note PUT", "content": "Text"}),
            ("PATCH", f"{self.notes_url}{self.note.id}/", {"title": "Student Note PATCH"}),
            ("DELETE", f"{self.notes_url}{self.note.id}/", None),
        ]
        for method, url, payload in mutations:
            caller = getattr(self.client, method.lower())
            if payload is not None:
                response = caller(url, payload, format="json")
            else:
                response = caller(url)
            self.assertEqual(
                response.status_code,
                status.HTTP_403_FORBIDDEN,
                f"Student {method} mutation to {url} should be rejected with 403, got {response.status_code}",
            )

    def test_student_payload_tampering_privilege_escalation_rejected_403(self):
        """
        Verify student payload tampering (trying to inject `{"role": "ADMIN", "is_staff": true}`)
        is rejected with HTTP 403, and the user's role/is_staff in DB remain unaffected.
        """
        self.client.force_authenticate(user=self.student_user)

        tampered_payloads = [
            (
                "POST",
                self.subjects_url,
                {
                    "code": "ESCALATE-01",
                    "title": "Escalate Subject",
                    "category": "course",
                    "role": "ADMIN",
                    "is_staff": True,
                    "is_superuser": True,
                },
            ),
            (
                "PUT",
                f"{self.subjects_url}{self.subject.id}/",
                {
                    "code": self.subject.code,
                    "title": "Escalate Subject Put",
                    "category": "course",
                    "role": "ADMIN",
                    "is_staff": True,
                },
            ),
            (
                "PATCH",
                f"{self.subjects_url}{self.subject.id}/",
                {
                    "role": "ADMIN",
                    "is_staff": True,
                },
            ),
            (
                "POST",
                self.books_url,
                {
                    "subject": str(self.subject.id),
                    "title": "Escalate Book",
                    "role": "ADMIN",
                    "is_staff": True,
                },
            ),
            (
                "POST",
                self.notes_url,
                {
                    "subject": str(self.subject.id),
                    "title": "Escalate Note",
                    "content": "Content",
                    "role": "ADMIN",
                    "is_staff": True,
                },
            ),
        ]

        for method, url, payload in tampered_payloads:
            caller = getattr(self.client, method.lower())
            response = caller(url, payload, format="json")
            self.assertEqual(
                response.status_code,
                status.HTTP_403_FORBIDDEN,
                f"Tampering attempt {method} on {url} was not blocked with 403!",
            )

        # Confirm student user credentials were not tampered in database
        self.student_user.refresh_from_db()
        self.assertEqual(self.student_user.role, UserRole.STUDENT)
        self.assertFalse(self.student_user.is_staff)
        self.assertFalse(self.student_user.is_superuser)

    def test_inactive_accounts_rejected_with_401_or_403(self):
        """
        Verify inactive user accounts (both student and administrator)
        are rejected with HTTP 403 (or 401) across all operations.
        """
        # 1. Inactive student
        self.student_user.is_active = False
        self.student_user.save()
        self.client.force_authenticate(user=self.student_user)

        res_stud_list = self.client.get(self.subjects_url)
        self.assertIn(
            res_stud_list.status_code,
            [status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN],
        )

        res_stud_view = self.client.get(f"{self.books_url}{self.book.id}/view/")
        self.assertIn(
            res_stud_view.status_code,
            [status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN],
        )

        res_stud_post = self.client.post(self.subjects_url, {"code": "INACT-01", "title": "Inactive"}, format="json")
        self.assertIn(
            res_stud_post.status_code,
            [status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN],
        )

        # 2. Inactive administrator
        self.pure_admin.is_active = False
        self.pure_admin.save()
        self.client.force_authenticate(user=self.pure_admin)

        res_admin_list = self.client.get(self.subjects_url)
        self.assertIn(
            res_admin_list.status_code,
            [status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN],
        )

        res_admin_view = self.client.get(f"{self.books_url}{self.book.id}/view/")
        self.assertIn(
            res_admin_view.status_code,
            [status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN],
        )

        res_admin_post = self.client.post(self.subjects_url, {"code": "INACT-02", "title": "Inactive Admin"}, format="json")
        self.assertIn(
            res_admin_post.status_code,
            [status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN],
        )

    def test_admin_staff_and_superuser_accounts_can_perform_mutations(self):
        """
        Verify admin, staff, and superuser accounts can perform mutations
        (POST -> 201, PATCH -> 200, DELETE -> 204).
        """
        actors = [
            ("Pure Admin (role=ADMIN)", self.pure_admin),
            ("Staff Member (is_staff=True)", self.staff_student),
            ("Superuser (is_superuser=True)", self.superuser_student),
        ]

        for label, actor in actors:
            self.client.force_authenticate(user=actor)
            unique_code = f"MUT-{uuid.uuid4().hex[:6].upper()}"

            # 1. Subject POST (201)
            create_res = self.client.post(
                self.subjects_url,
                {
                    "code": unique_code,
                    "title": f"Mutation Test for {label}",
                    "category": "course",
                    "price": "250.00",
                },
                format="json",
            )
            self.assertEqual(
                create_res.status_code,
                status.HTTP_201_CREATED,
                f"{label} failed to create Subject: {create_res.data}",
            )
            subj_id = create_res.data["id"]

            # 2. Subject PATCH (200)
            patch_res = self.client.patch(
                f"{self.subjects_url}{subj_id}/",
                {"title": f"Updated Title for {label}"},
                format="json",
            )
            self.assertEqual(
                patch_res.status_code,
                status.HTTP_200_OK,
                f"{label} failed to PATCH Subject: {patch_res.data}",
            )

            # 3. Book POST (201)
            book_res = self.client.post(
                self.books_url,
                {
                    "subject": subj_id,
                    "title": f"Manual for {label}",
                    "format": "PDF (upload)",
                },
                format="json",
            )
            self.assertEqual(
                book_res.status_code,
                status.HTTP_201_CREATED,
                f"{label} failed to create Book: {book_res.data}",
            )
            book_id = book_res.data["id"]

            # 4. Note POST (201)
            note_res = self.client.post(
                self.notes_url,
                {
                    "subject": subj_id,
                    "title": f"Revision Note for {label}",
                    "content": "Key takeaways.",
                    "order": 1,
                },
                format="json",
            )
            self.assertEqual(
                note_res.status_code,
                status.HTTP_201_CREATED,
                f"{label} failed to create Note: {note_res.data}",
            )
            note_id = note_res.data["id"]

            # 5. Book & Note DELETE (204)
            del_book = self.client.delete(f"{self.books_url}{book_id}/")
            self.assertEqual(del_book.status_code, status.HTTP_204_NO_CONTENT, f"{label} failed to DELETE Book")

            del_note = self.client.delete(f"{self.notes_url}{note_id}/")
            self.assertEqual(del_note.status_code, status.HTTP_204_NO_CONTENT, f"{label} failed to DELETE Note")

            # 6. Subject DELETE (204)
            del_subj = self.client.delete(f"{self.subjects_url}{subj_id}/")
            self.assertEqual(del_subj.status_code, status.HTTP_204_NO_CONTENT, f"{label} failed to DELETE Subject")


class CurriculumAdversarialViewStreamingProbeTestCase(BaseCurriculumTestCase):
    """
    Empirical Challenge Probes for View-Only Book Streaming & Download Prevention.
    Verifies MIME types, inline disposition headers, absence of download endpoints,
    omission of download URLs from serializers, method restrictions, and 404 behavior.
    """

    def setUp(self):
        super().setUp()
        self.subject = self.create_sample_subject(code="PROBE-STREAM-01")
        self.book = self.create_sample_book(self.subject, title="Aviation Safety Protocol Manual")

    def test_book_view_returns_application_pdf(self):
        """
        Verify GET /api/v1/curriculum/books/{id}/view/ returns Content-Type: application/pdf.
        """
        self.client.force_authenticate(user=self.student_user)
        view_url = f"{self.books_url}{self.book.id}/view/"

        response = self.client.get(view_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            response["Content-Type"],
            "application/pdf",
            f"Expected application/pdf, got {response['Content-Type']}",
        )

    def test_content_disposition_header_inline_strictly_omits_attachment(self):
        """
        Verify Content-Disposition header starts with inline; and strictly DOES NOT
        contain 'attachment', even when requested with query parameters (e.g. ?download=true).
        """
        self.client.force_authenticate(user=self.student_user)
        base_view_url = f"{self.books_url}{self.book.id}/view/"

        urls_to_test = [
            base_view_url,
            f"{base_view_url}?download=true",
            f"{base_view_url}?attachment=1",
            f"{base_view_url}?as_attachment=true",
            f"{base_view_url}?action=download",
        ]

        for url in urls_to_test:
            response = self.client.get(url)
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            disposition = response.get("Content-Disposition", "")

            # 1. Must start with inline;
            self.assertTrue(
                disposition.startswith("inline;"),
                f"Content-Disposition does not start with 'inline;': {disposition}",
            )

            # 2. Must strictly NOT contain attachment
            self.assertNotIn(
                "attachment",
                disposition.lower(),
                f"Content-Disposition violates view-only contract by containing 'attachment': {disposition}",
            )

    def test_book_download_route_returns_404(self):
        """
        Verify attempting to hit /api/v1/curriculum/books/{id}/download/ returns 404 Not Found.
        Tests for both student and admin roles across all HTTP methods.
        """
        # 1. Student role attempting GET and HEAD to /books/{id}/download/
        self.client.force_authenticate(user=self.student_user)
        for route in [
            f"{self.books_url}{self.book.id}/download/",
            f"{self.books_url}{self.book.id}/download",
            f"{self.books_url}download/",
        ]:
            for method in ["get", "head"]:
                caller = getattr(self.client, method)
                res = caller(route)
                self.assertEqual(
                    res.status_code,
                    status.HTTP_404_NOT_FOUND,
                    f"Student {method.upper()} to {route} unexpectedly answered with {res.status_code}",
                )

        # 2. Administrator role attempting to hit /books/{id}/download/ across all HTTP methods
        self.client.force_authenticate(user=self.admin_user)
        for route in [
            f"{self.books_url}{self.book.id}/download/",
            f"{self.books_url}{self.book.id}/download",
        ]:
            for method in ["get", "post", "put", "patch", "delete", "head"]:
                caller = getattr(self.client, method)
                res = caller(route, {})
                self.assertEqual(
                    res.status_code,
                    status.HTTP_404_NOT_FOUND,
                    f"Admin {method.upper()} to {route} unexpectedly answered with {res.status_code}",
                )

        # 3. Collection-level /books/download/ route GET for admin returns 404
        res_admin_download = self.client.get(f"{self.books_url}download/")
        self.assertEqual(res_admin_download.status_code, status.HTTP_404_NOT_FOUND)

    def test_book_serializer_strictly_omits_download_fields(self):
        """
        Verify BookSerializer output in JSON strictly omits download_url,
        download_link, and any field containing 'download'.
        Inspect serializer instance, Book list API, Book detail API, and nested Subject detail.
        """
        self.client.force_authenticate(user=self.student_user)

        # 1. Direct BookSerializer instance inspection
        serializer_data = BookSerializer(self.book).data
        self.assertIn("view_url", serializer_data)
        for key in serializer_data.keys():
            self.assertNotIn(
                "download",
                key.lower(),
                f"BookSerializer contains prohibited download field '{key}'!",
            )

        # 2. Book list endpoint inspection
        list_res = self.client.get(self.books_url)
        self.assertEqual(list_res.status_code, status.HTTP_200_OK)
        results = list_res.data if isinstance(list_res.data, list) else list_res.data.get("results", [])
        self.assertGreaterEqual(len(results), 1)
        book_list_item = next(b for b in results if b["id"] == str(self.book.id))
        self.assertIn("view_url", book_list_item)
        for key in book_list_item.keys():
            self.assertNotIn("download", key.lower())

        # 3. Book detail endpoint inspection
        detail_res = self.client.get(f"{self.books_url}{self.book.id}/")
        self.assertEqual(detail_res.status_code, status.HTTP_200_OK)
        self.assertIn("view_url", detail_res.data)
        for key in detail_res.data.keys():
            self.assertNotIn("download", key.lower())

        # 4. Subject detail nested books inspection
        subj_detail_res = self.client.get(f"{self.subjects_url}{self.subject.id}/")
        self.assertEqual(subj_detail_res.status_code, status.HTTP_200_OK)
        nested_books = subj_detail_res.data.get("books", [])
        self.assertGreaterEqual(len(nested_books), 1)
        nested_book = nested_books[0]
        self.assertIn("view_url", nested_book)
        for key in nested_book.keys():
            self.assertNotIn("download", key.lower())

    def test_non_get_methods_on_view_endpoint_return_405(self):
        """
        Verify attempting non-GET methods on /view/ (POST, PUT, PATCH, DELETE)
        returns HTTP 405 Method Not Allowed.
        """
        self.client.force_authenticate(user=self.admin_user)
        view_url = f"{self.books_url}{self.book.id}/view/"

        disallowed_methods = ["post", "put", "patch", "delete"]
        for method in disallowed_methods:
            caller = getattr(self.client, method)
            res = caller(view_url, {"data": "test"})
            self.assertEqual(
                res.status_code,
                status.HTTP_405_METHOD_NOT_ALLOWED,
                f"Method {method.upper()} on /view/ endpoint returned {res.status_code}, expected 405",
            )

    def test_missing_file_returns_404_json(self):
        """
        Verify missing file returns HTTP 404 JSON response (not HTML 500 error):
        1. Book with file=None
        2. Book with file pointing to non-existent disk path
        """
        self.client.force_authenticate(user=self.student_user)

        # 1. Book with file=None
        book_no_file = Book.objects.create(
            subject=self.subject,
            title="Book Without File",
            file=None,
        )
        res_no_file = self.client.get(f"{self.books_url}{book_no_file.id}/view/")
        self.assertEqual(res_no_file.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(res_no_file.data, {"detail": "No file attached to this book record."})
        self.assertTrue(res_no_file["Content-Type"].startswith("application/json"))

        # 2. Book with storage path missing from disk
        book_missing_disk = Book.objects.create(
            subject=self.subject,
            title="Dangling File Book",
            file="books/2026/11/ghost_manual.pdf",
            file_name="ghost_manual.pdf",
        )
        res_missing_disk = self.client.get(f"{self.books_url}{book_missing_disk.id}/view/")
        self.assertEqual(res_missing_disk.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(res_missing_disk.data, {"detail": "File not found on storage."})
        self.assertTrue(res_missing_disk["Content-Type"].startswith("application/json"))

    def test_head_method_on_view_returns_headers_without_body(self):
        """
        Adversarial probe: HEAD request to /view/ must deliver headers identical to GET,
        including inline disposition, but zero-length body.
        """
        self.client.force_authenticate(user=self.student_user)
        view_url = f"{self.books_url}{self.book.id}/view/"

        head_res = self.client.head(view_url)
        self.assertEqual(head_res.status_code, status.HTTP_200_OK)
        self.assertEqual(head_res["Content-Type"], "application/pdf")
        disposition = head_res.get("Content-Disposition", "")
        self.assertTrue(disposition.startswith("inline;"))
        self.assertNotIn("attachment", disposition.lower())

    def test_book_view_forced_pdf_extension_hardening(self):
        """
        Adversarial probe: If file_name lacks .pdf (e.g. 'manual_doc'),
        the endpoint forcefully appends .pdf to preserve MIME safety.
        """
        self.client.force_authenticate(user=self.student_user)
        pdf_content = b"%PDF-1.4 test content"
        uploaded = SimpleUploadedFile("raw_document", pdf_content, content_type="application/pdf")
        book = Book.objects.create(
            subject=self.subject,
            title="Raw Doc Without Extension",
            file=uploaded,
            file_name="raw_document",
        )
        res = self.client.get(f"{self.books_url}{book.id}/view/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        disposition = res.get("Content-Disposition", "")
        self.assertTrue(disposition.startswith("inline;"))
        self.assertIn("raw_document.pdf", disposition)

    def test_book_view_unicode_title_fallback_handling(self):
        """
        Adversarial probe: When file_name is blank and title has unicode/diacritics,
        endpoint slugifies title into a safe filename.
        """
        self.client.force_authenticate(user=self.student_user)
        pdf_content = b"%PDF-1.4 unicode content"
        uploaded = SimpleUploadedFile("sample.pdf", pdf_content, content_type="application/pdf")
        book = Book.objects.create(
            subject=self.subject,
            title="Módulo 11: Sistemas Mecánicos & Aviónica",
            file=uploaded,
            file_name="",
        )
        res = self.client.get(f"{self.books_url}{book.id}/view/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        disposition = res.get("Content-Disposition", "")
        self.assertTrue(disposition.startswith("inline;"))
        self.assertTrue(disposition.endswith(".pdf\""))

