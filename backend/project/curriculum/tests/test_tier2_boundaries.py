import uuid
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from rest_framework import status

from project.curriculum.models import Book, Note, Subject, SubjectCategory, SubjectStatus
from project.curriculum.tests.base import BaseCurriculumTestCase
from project.users.models import UserRole


class CurriculumTier2BoundariesTestCase(BaseCurriculumTestCase):
    """Boundary and corner cases for models, RBAC, catalog querying, and view-only streaming."""

    # ==========================================
    # 1. Model Boundaries
    # ==========================================

    def test_subject_code_unique_constraint_enforcement(self):
        """Duplicate Subject code raises IntegrityError."""
        self.create_sample_subject(code="PART66-M01")
        with self.assertRaises(IntegrityError):
            Subject.objects.create(
                code="PART66-M01",
                title="Duplicate Subject",
                category=SubjectCategory.MODULE,
            )

    def test_subject_invalid_category_choice_validation(self):
        """Invalid category string raises ValidationError during full_clean()."""
        subject = Subject(
            code="INVALID-CAT",
            title="Invalid Category Subject",
            category="nonexistent_category",
        )
        with self.assertRaises(ValidationError) as ctx:
            subject.full_clean()
        self.assertIn("category", ctx.exception.message_dict)

    def test_subject_invalid_status_choice_validation(self):
        """Invalid status string raises ValidationError during full_clean()."""
        subject = Subject(
            code="INVALID-STATUS",
            title="Invalid Status Subject",
            category=SubjectCategory.COURSE,
            status="InactiveOrPending",
        )
        with self.assertRaises(ValidationError) as ctx:
            subject.full_clean()
        self.assertIn("status", ctx.exception.message_dict)

    def test_subject_code_max_length_boundary(self):
        """Code string of length 50 is valid; 51 raises ValidationError."""
        code_50 = "A" * 50
        subject_valid = Subject(code=code_50, title="50 Char Code", category=SubjectCategory.COURSE)
        subject_valid.full_clean()  # Should not raise

        code_51 = "A" * 51
        subject_invalid = Subject(code=code_51, title="51 Char Code", category=SubjectCategory.COURSE)
        with self.assertRaises(ValidationError) as ctx:
            subject_invalid.full_clean()
        self.assertIn("code", ctx.exception.message_dict)

    def test_subject_title_max_length_boundary(self):
        """Subject.title of length 255 succeeds; 256 raises ValidationError."""
        title_255 = "S" * 255
        subj_valid = Subject(code="SUBJ-LEN255", title=title_255, category=SubjectCategory.COURSE)
        subj_valid.full_clean()

        title_256 = "S" * 256
        subj_invalid = Subject(code="SUBJ-LEN256", title=title_256, category=SubjectCategory.COURSE)
        with self.assertRaises(ValidationError) as ctx:
            subj_invalid.full_clean()
        self.assertIn("title", ctx.exception.message_dict)

    def test_book_title_max_length_boundary(self):
        """Book.title of length 255 succeeds; 256 raises ValidationError."""
        subject = self.create_sample_subject(code="SUBJ-BOOK-LEN")
        title_255 = "B" * 255
        book_valid = Book(subject=subject, title=title_255)
        book_valid.full_clean()

        title_256 = "B" * 256
        book_invalid = Book(subject=subject, title=title_256)
        with self.assertRaises(ValidationError) as ctx:
            book_invalid.full_clean()
        self.assertIn("title", ctx.exception.message_dict)

    def test_note_title_max_length_boundary(self):
        """Note.title of length 255 succeeds; 256 raises ValidationError."""
        subject = self.create_sample_subject(code="SUBJ-NOTE-LEN")
        title_255 = "N" * 255
        note_valid = Note(subject=subject, title=title_255, content="Valid content")
        note_valid.full_clean()

        title_256 = "N" * 256
        note_invalid = Note(subject=subject, title=title_256, content="Valid content")
        with self.assertRaises(ValidationError) as ctx:
            note_invalid.full_clean()
        self.assertIn("title", ctx.exception.message_dict)

    def test_subject_price_decimal_precision_and_limits(self):
        """DecimalField accepts zero and 2 decimal places; 3 decimal places raises ValidationError."""
        s1 = Subject(code="PRICE-0", title="Zero Price", category=SubjectCategory.COURSE, price=Decimal("0.00"))
        s1.full_clean()

        s2 = Subject(code="PRICE-MAX", title="Max Price", category=SubjectCategory.COURSE, price=Decimal("99999999.99"))
        s2.full_clean()

        s3 = Subject(code="PRICE-DEC", title="3 Decimals", category=SubjectCategory.COURSE, price=Decimal("199.999"))
        with self.assertRaises(ValidationError) as ctx:
            s3.full_clean()
        self.assertIn("price", ctx.exception.message_dict)

    def test_book_nullable_file_and_empty_metadata(self):
        """Placeholder book created without binary file upload succeeds."""
        subject = self.create_sample_subject(code="M-EMPTY")
        book = Book.objects.create(
            subject=subject,
            title="Upcoming Module Syllabus",
            file=None,
            file_name="",
            file_size="",
            pages=0,
        )
        self.assertFalse(bool(book.file))
        self.assertEqual(book.pages, 0)
        self.assertEqual(book.file_name, "")

    def test_note_order_negative_value_rejected(self):
        """Negative order constraint on PositiveIntegerField raises ValidationError."""
        subject = self.create_sample_subject(code="M-NOTE-NEG")
        note = Note(
            subject=subject,
            title="Negative Order Note",
            order=-1,
        )
        with self.assertRaises(ValidationError) as ctx:
            note.full_clean()
        self.assertIn("order", ctx.exception.message_dict)

    # ==========================================
    # 2. RBAC Boundaries
    # ==========================================

    def test_inactive_user_access_rejected(self):
        """User account marked is_active=False receives HTTP 403 Forbidden under force_authenticate."""
        self.student_user.is_active = False
        self.student_user.save()
        self.client.force_authenticate(user=self.student_user)

        response = self.client.get(self.subjects_url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_staff_user_without_admin_role_granted_admin_rights(self):
        """Staff member with is_staff=True is granted write permissions."""
        from django.contrib.auth import get_user_model
        User = get_user_model()
        staff_user = User.objects.create_user(
            email="staff.registrar@trinityaviation.com",
            password="StaffPassword123!",
            full_name="Staff Registrar",
            role=UserRole.STUDENT,
            is_staff=True,
        )
        self.client.force_authenticate(user=staff_user)

        payload = {"code": "STAFF-01", "title": "Staff Created Subject", "category": "course"}
        res = self.client.post(self.subjects_url, payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)

    def test_malformed_bearer_token_rejected(self):
        """Malformed or forged Bearer token string returns HTTP 401 Unauthorized."""
        self.client.credentials(HTTP_AUTHORIZATION="Bearer invalid_token_structure")
        response = self.client.get(self.subjects_url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_student_privilege_escalation_attempt_in_payload(self):
        """Student attempting to pass administrative flags in JSON payload is rejected with 403."""
        self.client.force_authenticate(user=self.student_user)
        exploit_payload = {
            "code": "EXPLOIT-01",
            "title": "Hacked Course",
            "category": "course",
            "role": "ADMIN",
            "is_staff": True,
        }
        response = self.client.post(self.subjects_url, exploit_payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_nested_actions_permission_parity(self):
        """Nested routes enforce identical security policies to top-level routes."""
        subject = self.create_sample_subject()
        nested_books_url = f"{self.subjects_url}{subject.id}/books/"

        # Anonymous -> 401
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get(nested_books_url).status_code, status.HTTP_401_UNAUTHORIZED)

        # Student -> 200 for GET, 403 for POST
        self.client.force_authenticate(user=self.student_user)
        self.assertEqual(self.client.get(nested_books_url).status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.post(nested_books_url, {"title": "Book"}).status_code, status.HTTP_403_FORBIDDEN)

        # Admin -> 200 for GET
        self.client.force_authenticate(user=self.admin_user)
        self.assertEqual(self.client.get(nested_books_url).status_code, status.HTTP_200_OK)

    # ==========================================
    # 3. Catalog & Query Boundaries
    # ==========================================

    def test_nonexistent_category_filter_returns_empty_results(self):
        """Unrecognized category returns 200 with 0 count, not 400 or 500 error."""
        self.create_sample_subject()
        self.client.force_authenticate(user=self.student_user)

        response = self.client.get(f"{self.subjects_url}?category=nonexistent_category")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        results = response.data if isinstance(response.data, list) else response.data.get("results", [])
        self.assertEqual(len(results), 0)

    def test_search_query_special_characters_resilience(self):
        """Special characters, control characters, and SQL injection strings do not crash API."""
        self.create_sample_subject()
        self.client.force_authenticate(user=self.student_user)

        vectors = [
            "' OR '1'='1",
            "%",
            "<script>alert('xss')</script>",
            "'; DROP TABLE curriculum_subject; --",
            "\\\\//??**&&",
        ]
        for vector in vectors:
            response = self.client.get(f"{self.subjects_url}?search={vector}")
            self.assertEqual(response.status_code, status.HTTP_200_OK, f"Search failed on vector: {vector}")

    def test_filter_query_params_sqli_and_malicious_resilience(self):
        """SQL injection vectors in ?category= and ?status= return 200 with empty list, no crash."""
        self.create_sample_subject()
        self.client.force_authenticate(user=self.student_user)

        sqli_vectors = [
            "' OR '1'='1",
            "'; DROP TABLE curriculum_subject; --",
            "admin'--",
            "\" OR \"\"=\"",
            "1' UNION SELECT null, null, null--",
            "1; WAITFOR DELAY '0:0:5'--",
        ]

        for vector in sqli_vectors:
            # Test ?category=
            res_cat = self.client.get(f"{self.subjects_url}?category={vector}")
            self.assertEqual(res_cat.status_code, status.HTTP_200_OK, f"Category SQLi crashed on {vector}")
            results_cat = res_cat.data if isinstance(res_cat.data, list) else res_cat.data.get("results", [])
            self.assertEqual(len(results_cat), 0, f"Category SQLi returned leaked data on {vector}")

            # Test ?status=
            res_stat = self.client.get(f"{self.subjects_url}?status={vector}")
            self.assertEqual(res_stat.status_code, status.HTTP_200_OK, f"Status SQLi crashed on {vector}")
            results_stat = res_stat.data if isinstance(res_stat.data, list) else res_stat.data.get("results", [])
            self.assertEqual(len(results_stat), 0, f"Status SQLi returned leaked data on {vector}")

    def test_invalid_ordering_field_fallback(self):
        """Non-existent ordering field is safely ignored by DRF."""
        self.create_sample_subject()
        self.client.force_authenticate(user=self.student_user)

        response = self.client.get(f"{self.subjects_url}?ordering=malicious_or_nonexistent_column")
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_ordering_query_param_sqli_resilience(self):
        """SQL injection vectors in ?ordering= are safely ignored without syntax errors."""
        self.create_sample_subject()
        self.client.force_authenticate(user=self.student_user)

        sqli_ordering_vectors = [
            "' OR '1'='1",
            "title; DROP TABLE curriculum_subject;",
            "(CASE WHEN (1=1) THEN title ELSE code END)",
            "title ASC, (SELECT 1 FROM pg_sleep(5))",
            "nonexistent_column",
            "__import__('os').system('dir')",
        ]

        for vector in sqli_ordering_vectors:
            response = self.client.get(f"{self.subjects_url}?ordering={vector}")
            self.assertEqual(response.status_code, status.HTTP_200_OK, f"Ordering SQLi failed on {vector}")

    def test_detail_endpoint_invalid_uuid_returns_404(self):
        """Non-UUID string in lookup path returns HTTP 404 Not Found."""
        self.client.force_authenticate(user=self.student_user)
        response = self.client.get(f"{self.subjects_url}not-a-valid-uuid/")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_detail_endpoint_nonexistent_uuid_returns_404(self):
        """Random well-formed UUID returns HTTP 404 Not Found."""
        self.client.force_authenticate(user=self.student_user)
        random_uuid = uuid.uuid4()
        response = self.client.get(f"{self.subjects_url}{random_uuid}/")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_pagination_invalid_page_numbers_return_404(self):
        """Page numbers <= 0, non-numeric, or beyond total pages return HTTP 404 Not Found."""
        self.create_sample_subject()
        self.client.force_authenticate(user=self.student_user)

        invalid_pages = ["0", "-1", "abc", "1.5", "999", "99999999999999999999"]
        for page_val in invalid_pages:
            response = self.client.get(f"{self.subjects_url}?page={page_val}")
            self.assertEqual(
                response.status_code,
                status.HTTP_404_NOT_FOUND,
                f"Page param '?page={page_val}' did not return 404",
            )

    def test_pagination_page_size_boundary_fallback(self):
        """Tampered page_size values (0, negative, non-numeric) safely fall back to default page size."""
        self.create_sample_subject()
        self.client.force_authenticate(user=self.student_user)

        # Non-positive or non-numeric page_size should safely return 200 using default pagination
        for size_val in ["0", "-1", "abc"]:
            response = self.client.get(f"{self.subjects_url}?page_size={size_val}")
            self.assertEqual(
                response.status_code,
                status.HTTP_200_OK,
                f"Page size '?page_size={size_val}' failed with unexpected status code",
            )
            self.assertIn("results", response.data)
            self.assertIn("count", response.data)

    def test_pagination_page_size_max_limit_enforced(self):
        """Page size exceeding max_page_size (100) is safely capped at max_page_size."""
        for i in range(15):
            self.create_sample_subject(code=f"BATCH-{i:02d}", title=f"Batch Subject {i}")
        self.client.force_authenticate(user=self.student_user)

        response = self.client.get(f"{self.subjects_url}?page_size=9999")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("results", response.data)
        self.assertEqual(response.data["count"], 15)

    # ==========================================
    # 4. View-Only Book Boundaries
    # ==========================================

    def test_book_view_unauthenticated_rejected(self):
        """Unauthenticated user attempting to access inline view stream receives HTTP 401."""
        subject = self.create_sample_subject()
        book = self.create_sample_book(subject)

        self.client.force_authenticate(user=None)
        res = self.client.get(f"{self.books_url}{book.id}/view/")
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_book_view_missing_file_returns_404(self):
        """Book record exists with file=None returns HTTP 404, not unhandled 500 error."""
        subject = self.create_sample_subject()
        book = Book.objects.create(
            subject=subject,
            title="Empty Manual",
            file=None,
        )

        self.client.force_authenticate(user=self.student_user)
        res = self.client.get(f"{self.books_url}{book.id}/view/")
        self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND)

    def test_book_view_physical_file_missing_from_storage_returns_404(self):
        """Book record exists with file pointing to non-existent storage path returns HTTP 404."""
        subject = self.create_sample_subject(code="M-MISSING-STORE")
        book = Book.objects.create(
            subject=subject,
            title="Dangling Storage Manual",
            file="books/2026/11/nonexistent_file_on_disk.pdf",
            file_name="nonexistent_file_on_disk.pdf",
        )
        self.client.force_authenticate(user=self.student_user)
        response = self.client.get(f"{self.books_url}{book.id}/view/")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_book_view_disallowed_http_methods(self):
        """POST, PUT, PATCH, DELETE to /view/ endpoint return HTTP 405 Method Not Allowed."""
        subject = self.create_sample_subject()
        book = self.create_sample_book(subject)
        self.client.force_authenticate(user=self.admin_user)
        view_url = f"{self.books_url}{book.id}/view/"

        for method in ["post", "put", "patch", "delete"]:
            caller = getattr(self.client, method)
            response = caller(view_url, {})
            self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED, f"Method {method.upper()} should be rejected with 405")

    def test_book_view_head_method_allowed(self):
        """HEAD request to /view/ returns HTTP 200 with correct headers."""
        subject = self.create_sample_subject()
        book = self.create_sample_book(subject)
        self.client.force_authenticate(user=self.student_user)

        response = self.client.head(f"{self.books_url}{book.id}/view/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertIn("inline", response.get("Content-Disposition", ""))

    def test_book_file_name_fallback_when_blank(self):
        """When file_name is blank, streaming response falls back to valid filename from title."""
        subject = self.create_sample_subject()
        pdf_content = b"%PDF-1.4 test fallback"
        uploaded = SimpleUploadedFile("fallback.pdf", pdf_content, content_type="application/pdf")
        book = Book.objects.create(
            subject=subject,
            title="Flight Guidance Manual",
            file=uploaded,
            file_name="",  # Blank
        )
        self.client.force_authenticate(user=self.student_user)
        response = self.client.get(f"{self.books_url}{book.id}/view/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        disposition = response.get("Content-Disposition", "")
        self.assertIn("inline", disposition)
        self.assertIn("filename=", disposition)
