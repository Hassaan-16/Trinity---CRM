"""
Tier 5 Adversarial Challenge Probe Module 1 (Security & RBAC Challenger)
File: backend/project/curriculum/tests/test_tier5_adversarial_challenger_1.py

Adversarial White-Box Test Probes covering:
1. Dual-Role RBAC Security:
   - Anonymous access across ALL endpoints -> strict 401.
   - Authenticated student write restrictions -> strict 403.
   - Role spoofing attempts (headers, body injection, query parameters) -> rejected with 403.
   - Inactive accounts (student and admin) -> rejection (401/403).
2. View-Only Book Access & Anti-Download Hardening:
   - GET /books/{id}/view/ returns Content-Disposition: inline and application/pdf.
   - Strict absence of attachment headers under all parameters.
   - Strict 404 for any hidden or dynamic download/export routes.
   - HEAD requests return headers without body.
   - Non-existent UUID, non-UUID string, SQLi ID, missing physical file, file=None -> graceful 404 (no 500).
3. Decontamination of Recertification:
   - Zero presence of recertification fields across all API payloads and serializers.
   - Injected recertification write fields ignored/rejected.
4. Parameter Pollution & Malformed Inputs:
   - Non-UUIDs, SQLi payloads, oversized query strings on collection, detail, and nested routes.
"""

import os
import uuid
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework import status
from rest_framework.test import APIClient

from project.curriculum.api.v1.serializers import (
    BookSerializer,
    NoteSerializer,
    SubjectCreateUpdateSerializer,
    SubjectDetailSerializer,
    SubjectListSerializer,
)
from project.curriculum.models import Book, Note, Subject, SubjectCategory, SubjectStatus
from project.curriculum.tests.base import BaseCurriculumTestCase
from project.users.models import UserRole

User = get_user_model()


class CurriculumAdversarialRBACChallenger1TestCase(BaseCurriculumTestCase):
    """
    Empirical adversarial challenge suite for dual-role RBAC enforcement,
    anonymous blocking, role spoofing defense, and inactive account rejection.
    """

    def setUp(self):
        super().setUp()
        self.subject = self.create_sample_subject(code="ADV-RBAC-01")
        self.book = self.create_sample_book(self.subject, title="RBAC Probe Book")
        self.note = self.create_sample_note(self.subject, title="RBAC Probe Note")

        # Inactive student and inactive admin accounts
        self.inactive_student = User.objects.create_user(
            email="inactive.student@trinityaviation.com",
            password="Password123!",
            full_name="Deactivated Cadet",
            role=UserRole.STUDENT,
            is_active=False,
        )
        self.inactive_admin = User.objects.create_user(
            email="inactive.admin@trinityaviation.com",
            password="Password123!",
            full_name="Deactivated Admin",
            role=UserRole.ADMIN,
            is_staff=True,
            is_active=False,
        )

    def test_anonymous_users_strictly_receive_401_across_all_curriculum_endpoints(self):
        """
        Adversarial probe: Verify anonymous (unauthenticated) users receive strict
        HTTP 401 Unauthorized across all curriculum endpoints and methods.
        """
        self.client.force_authenticate(user=None)

        endpoints = [
            # Subjects
            ("GET", self.subjects_url, None),
            ("POST", self.subjects_url, {"code": "ANON-S1", "title": "Anon Subj", "category": "course"}),
            ("GET", f"{self.subjects_url}{self.subject.id}/", None),
            ("PUT", f"{self.subjects_url}{self.subject.id}/", {"code": "ANON-S1", "title": "Put Subj", "category": "course"}),
            ("PATCH", f"{self.subjects_url}{self.subject.id}/", {"title": "Patch Subj"}),
            ("DELETE", f"{self.subjects_url}{self.subject.id}/", None),
            # Nested Subjects Endpoints
            ("GET", f"{self.subjects_url}{self.subject.id}/books/", None),
            ("POST", f"{self.subjects_url}{self.subject.id}/books/", {"title": "Anon Nested Book"}),
            ("GET", f"{self.subjects_url}{self.subject.id}/notes/", None),
            ("POST", f"{self.subjects_url}{self.subject.id}/notes/", {"title": "Anon Nested Note"}),
            # Books
            ("GET", self.books_url, None),
            ("POST", self.books_url, {"subject": str(self.subject.id), "title": "Anon Book"}),
            ("GET", f"{self.books_url}{self.book.id}/", None),
            ("PUT", f"{self.books_url}{self.book.id}/", {"title": "Anon Book Put"}),
            ("PATCH", f"{self.books_url}{self.book.id}/", {"title": "Anon Book Patch"}),
            ("DELETE", f"{self.books_url}{self.book.id}/", None),
            ("GET", f"{self.books_url}{self.book.id}/view/", None),
            ("HEAD", f"{self.books_url}{self.book.id}/view/", None),
            # Notes
            ("GET", self.notes_url, None),
            ("POST", self.notes_url, {"subject": str(self.subject.id), "title": "Anon Note", "content": "Text"}),
            ("GET", f"{self.notes_url}{self.note.id}/", None),
            ("PUT", f"{self.notes_url}{self.note.id}/", {"title": "Anon Note Put", "content": "Text"}),
            ("PATCH", f"{self.notes_url}{self.note.id}/", {"title": "Anon Note Patch"}),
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
                f"Anonymous {method} request to {url} expected 401, got {response.status_code}",
            )

    def test_authenticated_students_strictly_forbidden_from_write_operations_403(self):
        """
        Adversarial probe: Authenticated student accounts can read (HTTP 200),
        but ALL write attempts (POST, PUT, PATCH, DELETE) receive strict HTTP 403 Forbidden.
        """
        self.client.force_authenticate(user=self.student_user)

        # 1. Verify read is 200
        read_checks = [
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
        for url in read_checks:
            res = self.client.get(url)
            self.assertEqual(res.status_code, status.HTTP_200_OK, f"Student GET {url} failed: {res.status_code}")

        # 2. Verify write operations receive strict 403 Forbidden
        write_probes = [
            ("POST", self.subjects_url, {"code": "STUD-01", "title": "Hacked Course", "category": "course"}),
            ("PUT", f"{self.subjects_url}{self.subject.id}/", {"code": self.subject.code, "title": "Mutated", "category": "course"}),
            ("PATCH", f"{self.subjects_url}{self.subject.id}/", {"title": "Mutated Patch"}),
            ("DELETE", f"{self.subjects_url}{self.subject.id}/", None),
            ("POST", f"{self.subjects_url}{self.subject.id}/books/", {"title": "Student Subj Book"}),
            ("POST", f"{self.subjects_url}{self.subject.id}/notes/", {"title": "Student Subj Note"}),
            ("POST", self.books_url, {"subject": str(self.subject.id), "title": "Student Direct Book"}),
            ("PUT", f"{self.books_url}{self.book.id}/", {"title": "Student Book Put"}),
            ("PATCH", f"{self.books_url}{self.book.id}/", {"title": "Student Book Patch"}),
            ("DELETE", f"{self.books_url}{self.book.id}/", None),
            ("POST", self.notes_url, {"subject": str(self.subject.id), "title": "Student Direct Note", "content": "Text"}),
            ("PUT", f"{self.notes_url}{self.note.id}/", {"title": "Student Note Put", "content": "Text"}),
            ("PATCH", f"{self.notes_url}{self.note.id}/", {"title": "Student Note Patch"}),
            ("DELETE", f"{self.notes_url}{self.note.id}/", None),
        ]

        for method, url, payload in write_probes:
            caller = getattr(self.client, method.lower())
            if payload is not None:
                response = caller(url, payload, format="json")
            else:
                response = caller(url)
            self.assertEqual(
                response.status_code,
                status.HTTP_403_FORBIDDEN,
                f"Student {method} request to {url} expected 403, got {response.status_code}",
            )

    def test_role_spoofing_via_headers_body_and_query_params_rejected(self):
        """
        Adversarial probe: Attacker attempts role spoofing via:
        1. HTTP headers (X-Role, X-Admin, Role, Is-Staff, Is-Superuser)
        2. Request body injection (role=ADMIN, is_staff=True, is_superuser=True)
        3. Query parameters (?role=ADMIN&is_staff=true)
        All must be strictly rejected with HTTP 403 Forbidden without elevating privileges.
        """
        self.client.force_authenticate(user=self.student_user)

        spoofed_headers = {
            "HTTP_X_ROLE": "ADMIN",
            "HTTP_X_ADMIN": "true",
            "HTTP_ROLE": "admin",
            "HTTP_IS_STAFF": "true",
            "HTTP_IS_SUPERUSER": "true",
            "HTTP_AUTHORIZATION_ROLE": "ADMIN",
        }

        # Probe 1: Header spoofing on Subject creation
        res_header_spoof = self.client.post(
            self.subjects_url,
            {"code": "SPOOF-HDR-01", "title": "Header Spoof Subject", "category": "course"},
            format="json",
            **spoofed_headers,
        )
        self.assertEqual(
            res_header_spoof.status_code,
            status.HTTP_403_FORBIDDEN,
            "Role spoofing via HTTP headers bypassed permissions!",
        )

        # Probe 2: Body injection spoofing on Subject creation
        res_body_spoof = self.client.post(
            self.subjects_url,
            {
                "code": "SPOOF-BODY-01",
                "title": "Body Spoof Subject",
                "category": "course",
                "role": "ADMIN",
                "is_staff": True,
                "is_superuser": True,
            },
            format="json",
        )
        self.assertEqual(
            res_body_spoof.status_code,
            status.HTTP_403_FORBIDDEN,
            "Role spoofing via body injection bypassed permissions!",
        )

        # Probe 3: Query param spoofing on Subject creation
        res_param_spoof = self.client.post(
            f"{self.subjects_url}?role=ADMIN&is_staff=true&is_superuser=true",
            {"code": "SPOOF-PARAM-01", "title": "Param Spoof Subject", "category": "course"},
            format="json",
        )
        self.assertEqual(
            res_param_spoof.status_code,
            status.HTTP_403_FORBIDDEN,
            "Role spoofing via query params bypassed permissions!",
        )

        # Probe 4: Body injection on Subject PATCH
        res_patch_spoof = self.client.patch(
            f"{self.subjects_url}{self.subject.id}/",
            {"role": "ADMIN", "is_staff": True, "title": "Privilege Escalation Title"},
            format="json",
            **spoofed_headers,
        )
        self.assertEqual(
            res_patch_spoof.status_code,
            status.HTTP_403_FORBIDDEN,
            "Student privilege escalation via PATCH bypassed permissions!",
        )

        # Confirm student user role and attributes in DB remain strictly unchanged
        self.student_user.refresh_from_db()
        self.assertEqual(self.student_user.role, UserRole.STUDENT)
        self.assertFalse(self.student_user.is_staff)
        self.assertFalse(self.student_user.is_superuser)

    def test_inactive_and_deactivated_accounts_rejected_across_all_actions(self):
        """
        Adversarial probe: Inactive or deactivated accounts (both student and administrator)
        must be rejected (HTTP 401 or HTTP 403) across all actions.
        """
        # 1. Inactive student
        self.client.force_authenticate(user=self.inactive_student)
        res_stud_get = self.client.get(self.subjects_url)
        self.assertIn(
            res_stud_get.status_code,
            [status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN],
            "Inactive student was not rejected on GET!",
        )

        res_stud_post = self.client.post(
            self.subjects_url,
            {"code": "INACT-01", "title": "Inactive Creation", "category": "course"},
            format="json",
        )
        self.assertIn(
            res_stud_post.status_code,
            [status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN],
            "Inactive student was not rejected on POST!",
        )

        # 2. Inactive administrator
        self.client.force_authenticate(user=self.inactive_admin)
        res_admin_get = self.client.get(self.subjects_url)
        self.assertIn(
            res_admin_get.status_code,
            [status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN],
            "Inactive admin was not rejected on GET!",
        )

        res_admin_post = self.client.post(
            self.subjects_url,
            {"code": "INACT-02", "title": "Inactive Admin Creation", "category": "course"},
            format="json",
        )
        self.assertIn(
            res_admin_post.status_code,
            [status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN],
            "Inactive admin was not rejected on POST!",
        )


class CurriculumAdversarialViewStreamingChallenger1TestCase(BaseCurriculumTestCase):
    """
    Empirical adversarial challenge suite for view-only book streaming:
    inline disposition headers, absence of download endpoints, HEAD request handling,
    and graceful error boundaries (non-UUID, non-existent ID, missing physical file).
    """

    def setUp(self):
        super().setUp()
        self.subject = self.create_sample_subject(code="ADV-STREAM-01")
        self.book = self.create_sample_book(self.subject, title="Aviation Regulations Manual")

    def test_book_view_endpoint_strict_inline_disposition_and_no_attachment(self):
        """
        Adversarial probe: GET /api/v1/curriculum/books/{id}/view/ returns:
        - HTTP 200 OK
        - Content-Type: application/pdf
        - Content-Disposition: inline; filename="..."
        - Strict absence of 'attachment' header under query parameter manipulation.
        """
        self.client.force_authenticate(user=self.student_user)
        view_url = f"{self.books_url}{self.book.id}/view/"

        tamper_params = [
            view_url,
            f"{view_url}?download=true",
            f"{view_url}?attachment=true",
            f"{view_url}?as_attachment=1",
            f"{view_url}?export=pdf",
            f"{view_url}?mode=download",
        ]

        for url in tamper_params:
            res = self.client.get(url)
            self.assertEqual(res.status_code, status.HTTP_200_OK, f"GET {url} failed with {res.status_code}")
            self.assertEqual(res["Content-Type"], "application/pdf")
            disposition = res.get("Content-Disposition", "")
            self.assertTrue(
                disposition.startswith("inline;"),
                f"Content-Disposition does not begin with 'inline;' on {url}: {disposition}",
            )
            self.assertNotIn(
                "attachment",
                disposition.lower(),
                f"Forbidden 'attachment' directive found in Content-Disposition on {url}: {disposition}",
            )

    def test_probe_hidden_or_dynamic_download_and_export_routes_strict_404_or_rejection(self):
        """
        Adversarial probe: Ensure no download or export endpoints exist anywhere on books or subjects.
        - Students receive 404 on SAFE_METHODS (GET, HEAD) and 403/404 on mutations.
        - Administrators receive strict 404 across all HTTP methods.
        - Unrecognized format suffixes (e.g. ?format=download) on view route yield strict 404.
        """
        # 1. Probing with format=download on view endpoint yields 404
        self.client.force_authenticate(user=self.student_user)
        res_bad_format = self.client.get(f"{self.books_url}{self.book.id}/view/?format=download")
        self.assertEqual(
            res_bad_format.status_code,
            status.HTTP_404_NOT_FOUND,
            f"Probed ?format=download returned {res_bad_format.status_code}, expected 404",
        )

        # 2. Student probing non-existent download routes
        probed_routes = [
            f"{self.books_url}{self.book.id}/download/",
            f"{self.books_url}{self.book.id}/download",
            f"{self.books_url}{self.book.id}/export/",
            f"{self.books_url}{self.book.id}/export",
            f"{self.books_url}download/",
            f"{self.books_url}export/",
            f"{self.subjects_url}{self.subject.id}/download/",
            f"{self.subjects_url}{self.subject.id}/export/",
            f"{self.subjects_url}download/",
        ]

        for route in probed_routes:
            # Safe methods (GET, HEAD) pass permission check and return 404 Not Found
            for method in ["get", "head"]:
                caller = getattr(self.client, method)
                res = caller(route)
                self.assertEqual(
                    res.status_code,
                    status.HTTP_404_NOT_FOUND,
                    f"Student {method.upper()} to {route} returned {res.status_code}, expected 404",
                )

            # Mutating methods (POST) are rejected either with 403 (RBAC) or 404 (Route not found)
            res_post = self.client.post(route, {})
            self.assertIn(
                res_post.status_code,
                [status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND],
                f"Student POST to {route} unexpectedly returned {res_post.status_code}",
            )

        # 3. Administrator probing non-existent download routes across HTTP methods
        self.client.force_authenticate(user=self.admin_user)
        # Direct action route on existing book (e.g. /books/{id}/download/) strictly returns 404
        for route in [
            f"{self.books_url}{self.book.id}/download/",
            f"{self.subjects_url}{self.subject.id}/download/",
        ]:
            for method in ["get", "post", "put", "patch", "delete", "head"]:
                caller = getattr(self.client, method)
                res = caller(route, {})
                self.assertEqual(
                    res.status_code,
                    status.HTTP_404_NOT_FOUND,
                    f"Admin {method.upper()} to {route} unexpectedly returned {res.status_code}, expected 404",
                )

        # Probing /books/download/ (where 'download' is interpreted as an invalid pk)
        # GET/HEAD yield 404 (invalid UUID in get_object), mutating methods yield 404 or 405 (Method Not Allowed)
        for route in [
            f"{self.books_url}download/",
            f"{self.subjects_url}download/",
        ]:
            for method in ["get", "head"]:
                caller = getattr(self.client, method)
                res = caller(route)
                self.assertEqual(
                    res.status_code,
                    status.HTTP_404_NOT_FOUND,
                    f"Admin {method.upper()} to {route} unexpectedly returned {res.status_code}, expected 404",
                )
            for method in ["post", "put", "patch", "delete"]:
                caller = getattr(self.client, method)
                res = caller(route, {})
                self.assertIn(
                    res.status_code,
                    [status.HTTP_404_NOT_FOUND, status.HTTP_405_METHOD_NOT_ALLOWED],
                    f"Admin {method.upper()} to {route} unexpectedly returned {res.status_code}",
                )

    def test_head_request_on_view_endpoint_delivers_headers_correctly(self):
        """
        Adversarial probe: HEAD request to /books/{id}/view/ returns HTTP 200,
        Content-Type application/pdf, inline Content-Disposition, and streaming FileResponse.
        """
        self.client.force_authenticate(user=self.student_user)
        view_url = f"{self.books_url}{self.book.id}/view/"

        head_res = self.client.head(view_url)
        self.assertEqual(head_res.status_code, status.HTTP_200_OK)
        self.assertEqual(head_res["Content-Type"], "application/pdf")
        disposition = head_res.get("Content-Disposition", "")
        self.assertTrue(disposition.startswith("inline;"))
        self.assertNotIn("attachment", disposition.lower())
        self.assertTrue(head_res.streaming)

    def test_view_endpoint_resilience_to_nonexistent_nonuuid_and_missing_files(self):
        """
        Adversarial probe: The view endpoint must gracefully return HTTP 404 (never 500) for:
        1. Non-existent UUID
        2. Non-UUID string
        3. SQL injection payload as ID
        4. Book record with file=None
        5. Book record with dangling missing physical file on disk
        """
        self.client.force_authenticate(user=self.student_user)

        # 1. Non-existent UUID -> 404
        non_existent_uuid = str(uuid.uuid4())
        res_non_existent = self.client.get(f"{self.books_url}{non_existent_uuid}/view/")
        self.assertEqual(res_non_existent.status_code, status.HTTP_404_NOT_FOUND)

        # 2. Non-UUID string -> 404
        res_non_uuid = self.client.get(f"{self.books_url}not-a-valid-uuid/view/")
        self.assertEqual(res_non_uuid.status_code, status.HTTP_404_NOT_FOUND)

        # 3. SQLi string as ID -> 404
        res_sqli = self.client.get(f"{self.books_url}' OR 1=1 --/view/")
        self.assertEqual(res_sqli.status_code, status.HTTP_404_NOT_FOUND)

        # 4. Book with file=None -> 404 JSON response
        book_none_file = Book.objects.create(
            subject=self.subject,
            title="Book With File None",
            file=None,
        )
        res_none_file = self.client.get(f"{self.books_url}{book_none_file.id}/view/")
        self.assertEqual(res_none_file.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(res_none_file.data, {"detail": "No file attached to this book record."})

        # 5. Book with missing physical file on disk -> 404 JSON response (no unhandled 500 FileNotFoundError)
        book_ghost_file = Book.objects.create(
            subject=self.subject,
            title="Ghost File Book",
            file="books/2026/11/ghost_nonexistent_manual.pdf",
            file_name="ghost_nonexistent_manual.pdf",
        )
        res_ghost_file = self.client.get(f"{self.books_url}{book_ghost_file.id}/view/")
        self.assertEqual(res_ghost_file.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(res_ghost_file.data, {"detail": "File not found on storage."})


class CurriculumAdversarialRecertificationDecontaminationChallenger1TestCase(BaseCurriculumTestCase):
    """
    Empirical adversarial challenge suite for complete decontamination of recertification logic.
    Exhaustively asserts zero presence of recertification fields across all serializer schemas,
    model metadata, and live API payloads.
    """

    def setUp(self):
        super().setUp()
        self.subject = self.create_sample_subject(code="ADV-DEC-01")
        self.book = self.create_sample_book(self.subject, title="Decon Handbook")
        self.note = self.create_sample_note(self.subject, title="Decon Note")

    def test_zero_recertification_fields_in_all_serializers(self):
        """
        Adversarial probe: Inspect serializer field names across all DRF serializers.
        None must contain recertification-related terms.
        """
        serializers_to_inspect = [
            SubjectListSerializer,
            SubjectDetailSerializer,
            SubjectCreateUpdateSerializer,
            BookSerializer,
            NoteSerializer,
        ]

        forbidden_terms = [
            "recert",
            "recertification",
            "last_certified",
            "recertification_interval_months",
            "recertification_interval",
            "is_recertification_required",
            "recertification_due",
        ]

        for ser_cls in serializers_to_inspect:
            declared_fields = ser_cls.Meta.fields
            for field_name in declared_fields:
                for term in forbidden_terms:
                    self.assertNotIn(
                        term,
                        field_name.lower(),
                        f"Serializer {ser_cls.__name__} violates decontamination with field '{field_name}'",
                    )

    def test_zero_recertification_in_live_api_response_payloads(self):
        """
        Adversarial probe: Recursively inspect JSON response payloads from all curriculum API
        endpoints to ensure zero occurrences of recertification terms.
        """
        self.client.force_authenticate(user=self.student_user)

        endpoints = [
            self.subjects_url,
            f"{self.subjects_url}{self.subject.id}/",
            f"{self.subjects_url}{self.subject.id}/books/",
            f"{self.subjects_url}{self.subject.id}/notes/",
            self.books_url,
            f"{self.books_url}{self.book.id}/",
            self.notes_url,
            f"{self.notes_url}{self.note.id}/",
        ]

        forbidden_terms = [
            "recert",
            "recertification",
            "last_certified",
            "recertification_interval_months",
        ]

        def assert_no_recert_keys(obj, path=""):
            if isinstance(obj, dict):
                for k, v in obj.items():
                    current_path = f"{path}.{k}" if path else k
                    for term in forbidden_terms:
                        self.assertNotIn(
                            term,
                            k.lower(),
                            f"Prohibited term '{term}' found in response key '{current_path}'",
                        )
                    assert_no_recert_keys(v, current_path)
            elif isinstance(obj, list):
                for idx, item in enumerate(obj):
                    assert_no_recert_keys(item, f"{path}[{idx}]")

        for url in endpoints:
            res = self.client.get(url)
            self.assertEqual(res.status_code, status.HTTP_200_OK, f"GET {url} failed: {res.status_code}")
            assert_no_recert_keys(res.data)

    def test_subject_mutations_ignore_or_reject_injected_recertification_fields(self):
        """
        Adversarial probe: Admin attempts to inject recertification fields into POST or PATCH payloads.
        Verify fields are ignored, never persisted, and no recertification attributes are added to Subject.
        """
        self.client.force_authenticate(user=self.admin_user)

        # 1. Injected fields on POST
        post_data = {
            "code": "DECON-INJECT-01",
            "title": "Injected Recert Subject",
            "category": "course",
            "price": "100.00",
            "last_certified": "2026-01-01",
            "recertification_interval_months": 24,
            "recertification": True,
        }
        res_post = self.client.post(self.subjects_url, post_data, format="json")
        self.assertEqual(res_post.status_code, status.HTTP_201_CREATED)

        created_subject = Subject.objects.get(code="DECON-INJECT-01")
        self.assertFalse(hasattr(created_subject, "last_certified"))
        self.assertFalse(hasattr(created_subject, "recertification_interval_months"))
        self.assertFalse(hasattr(created_subject, "recertification"))

        # 2. Injected fields on PATCH
        patch_data = {
            "last_certified": "2026-06-01",
            "recertification_interval_months": 12,
        }
        res_patch = self.client.patch(f"{self.subjects_url}{created_subject.id}/", patch_data, format="json")
        self.assertEqual(res_patch.status_code, status.HTTP_200_OK)

        created_subject.refresh_from_db()
        self.assertFalse(hasattr(created_subject, "last_certified"))
        self.assertFalse(hasattr(created_subject, "recertification_interval_months"))


class CurriculumAdversarialInputPollutionChallenger1TestCase(BaseCurriculumTestCase):
    """
    Empirical adversarial challenge suite for parameter pollution, SQL injection strings,
    malformed UUIDs, oversized query strings, and nested route boundaries.
    """

    def setUp(self):
        super().setUp()
        self.subject = self.create_sample_subject(code="ADV-POLL-01")
        self.book = self.create_sample_book(self.subject, title="Pollution Test Book")
        self.note = self.create_sample_note(self.subject, title="Pollution Test Note")

    def test_subject_filtering_parameter_pollution_and_sqli_resilience(self):
        """
        Adversarial probe: Test Subject catalog with SQLi, invalid choices, and malformed filters.
        Must return HTTP 200 with 0 count (graceful empty queryset) rather than HTTP 500 unhandled errors.
        """
        self.client.force_authenticate(user=self.student_user)

        malformed_queries = [
            "?category=' OR 1=1 --",
            "?category='; DROP TABLE curriculum_subject; --",
            "?category=INVALID_CATEGORY",
            "?status=' OR '1'='1",
            "?status=UNKNOWN_STATUS",
            "?category=course&category=module&category=UNKNOWN",
            "?search=' OR 1=1 --",
            "?search='; SELECT * FROM users; --",
            "?ordering=invalid_column_name",
            "?ordering=-unknown_attr,code",
        ]

        for query in malformed_queries:
            url = f"{self.subjects_url}{query}"
            res = self.client.get(url)
            self.assertEqual(
                res.status_code,
                status.HTTP_200_OK,
                f"Subject catalog failed with status {res.status_code} on malformed query {query}",
            )

    def test_book_and_note_filtering_with_non_uuid_and_sqli_resilience(self):
        """
        Adversarial probe: Filtering books or notes with non-UUID or SQLi strings in ?subject=
        must return HTTP 200 with count 0 (not unhandled Django ValidationError or 500).
        """
        self.client.force_authenticate(user=self.student_user)

        malformed_subject_params = [
            "not-a-valid-uuid",
            "' OR '1'='1",
            "12345",
            "'; DROP TABLE curriculum_book; --",
            "00000000-0000-0000-0000-000000000000",
            "undefined",
            "null",
        ]

        for param in malformed_subject_params:
            # Books filter probe
            book_url = f"{self.books_url}?subject={param}"
            book_res = self.client.get(book_url)
            self.assertEqual(
                book_res.status_code,
                status.HTTP_200_OK,
                f"Book catalog crashed on ?subject={param}: {book_res.status_code}",
            )
            book_count = book_res.data.get("count", len(book_res.data)) if isinstance(book_res.data, dict) else len(book_res.data)
            self.assertEqual(book_count, 0, f"Expected 0 books for malformed ?subject={param}, got {book_count}")

            # Notes filter probe
            note_url = f"{self.notes_url}?subject={param}"
            note_res = self.client.get(note_url)
            self.assertEqual(
                note_res.status_code,
                status.HTTP_200_OK,
                f"Note catalog crashed on ?subject={param}: {note_res.status_code}",
            )
            note_count = note_res.data.get("count", len(note_res.data)) if isinstance(note_res.data, dict) else len(note_res.data)
            self.assertEqual(note_count, 0, f"Expected 0 notes for malformed ?subject={param}, got {note_count}")

    def test_nested_routes_with_malformed_and_sqli_subject_id(self):
        """
        Adversarial probe: Nested routes /subjects/{id}/books/ and /subjects/{id}/notes/
        queried with malformed UUIDs or SQLi strings must return HTTP 404 Not Found (not 500).
        """
        self.client.force_authenticate(user=self.student_user)

        malformed_ids = [
            "not-a-uuid",
            "' OR 1=1 --",
            "12345",
            "00000000-0000-0000-0000-000000000000",
            "../admin/",
        ]

        for bad_id in malformed_ids:
            # Nested books
            url_books = f"{self.subjects_url}{bad_id}/books/"
            res_books = self.client.get(url_books)
            self.assertEqual(
                res_books.status_code,
                status.HTTP_404_NOT_FOUND,
                f"Nested books route {url_books} returned {res_books.status_code}, expected 404",
            )

            # Nested notes
            url_notes = f"{self.subjects_url}{bad_id}/notes/"
            res_notes = self.client.get(url_notes)
            self.assertEqual(
                res_notes.status_code,
                status.HTTP_404_NOT_FOUND,
                f"Nested notes route {url_notes} returned {res_notes.status_code}, expected 404",
            )

    def test_oversized_query_strings_and_parameter_lengths(self):
        """
        Adversarial probe: Oversized search and filter query parameters (4KB strings)
        must be handled gracefully with HTTP 200 without buffer overflow or 500 error.
        """
        self.client.force_authenticate(user=self.student_user)

        oversized_search = "A" * 4096
        res_search = self.client.get(f"{self.subjects_url}?search={oversized_search}")
        self.assertEqual(res_search.status_code, status.HTTP_200_OK)

        oversized_format = "B" * 4096
        res_format = self.client.get(f"{self.books_url}?format={oversized_format}")
        self.assertEqual(res_format.status_code, status.HTTP_200_OK)

        oversized_note_search = "C" * 4096
        res_note = self.client.get(f"{self.notes_url}?search={oversized_note_search}")
        self.assertEqual(res_note.status_code, status.HTTP_200_OK)
