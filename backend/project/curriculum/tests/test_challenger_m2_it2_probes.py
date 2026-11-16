import uuid
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework import status
from rest_framework.test import APIClient

from project.curriculum.models import Book, Note, Subject, SubjectCategory, SubjectStatus
from project.curriculum.tests.base import BaseCurriculumTestCase


class Milestone2Iteration2ChallengerTestCase(BaseCurriculumTestCase):
    """
    Empirical Adversarial Stress Harness for Milestone 2 Iteration 2:
    Deeply probes the 2 bug fixes from Iteration 1:
    1. Subject UUID validation on Book and Note endpoints (non-UUID strings, SQLi vectors, invalid UUID forms).
    2. Format filtering on Book endpoint (?format=PDF, ?format=EPUB, ?format=json, case-insensitivity, SQLi).
    """

    def setUp(self):
        super().setUp()
        self.non_raising_client = APIClient(raise_request_exception=False)
        self.non_raising_client.force_authenticate(user=self.student_user)

        # Create baseline test subjects and books
        self.subject_a = self.create_sample_subject(
            code="ADV-SUBJ-A",
            title="Avionics Systems",
            category=SubjectCategory.COURSE,
            status=SubjectStatus.ACTIVE,
        )
        self.subject_b = self.create_sample_subject(
            code="ADV-SUBJ-B",
            title="Propulsion Systems",
            category=SubjectCategory.MODULE,
            status=SubjectStatus.ACTIVE,
        )

        self.book_a_pdf = self.create_sample_book(
            self.subject_a,
            title="Avionics Handbook",
            format="PDF",
        )
        self.book_a_pdf_upload = self.create_sample_book(
            self.subject_a,
            title="Avionics Schematics",
            format="PDF (upload)",
        )
        self.book_a_epub = self.create_sample_book(
            self.subject_a,
            title="Avionics Study Guide",
            format="EPUB",
        )
        self.book_b_pdf = self.create_sample_book(
            self.subject_b,
            title="Turbine Guide",
            format="PDF",
        )

        self.note_a_1 = self.create_sample_note(
            self.subject_a,
            title="Wiring Basics",
            order=1,
        )
        self.note_b_1 = self.create_sample_note(
            self.subject_b,
            title="Blade Inspection",
            order=1,
        )

    # =========================================================================
    # Task 1: Non-UUID Subject Query Parameters on Books and Notes
    # =========================================================================

    def test_books_and_notes_non_uuid_subject_returns_200_count_0(self):
        """
        Verify that GET /books/?subject=not-a-uuid and GET /notes/?subject=not-a-uuid
        return HTTP 200 OK with count 0 (NOT HTTP 500).
        """
        for endpoint in [self.books_url, self.notes_url]:
            res = self.non_raising_client.get(f"{endpoint}?subject=not-a-uuid")
            self.assertEqual(
                res.status_code,
                status.HTTP_200_OK,
                f"Expected HTTP 200 for {endpoint}?subject=not-a-uuid, got {res.status_code}: {res.content}",
            )
            self.assertEqual(res.data.get("count"), 0)
            self.assertEqual(len(res.data.get("results", [])), 0)

    def test_books_and_notes_subject_sqli_vectors_resilience(self):
        """
        Verify that SQL injection strings on ?subject= return HTTP 200 with count 0 (NOT HTTP 500).
        """
        sqli_vectors = [
            "' OR '1'='1",
            "' OR '1'='1' --",
            "\" OR \"\"=\"",
            "1; DROP TABLE curriculum_book; --",
            "1; DROP TABLE curriculum_note; --",
            "1' UNION SELECT null, null, null--",
            "admin'--",
            "' OR sleep(5) --",
            "1; WAITFOR DELAY '0:0:5'--",
            "../../etc/passwd",
            "<script>alert(1)</script>",
            "RANDOM_NON_EXISTENT_VALUE_99999",
            "%00",
            "\x00",
        ]

        for vec in sqli_vectors:
            for endpoint in [self.books_url, self.notes_url]:
                res = self.non_raising_client.get(endpoint, {"subject": vec})
                self.assertIn(
                    res.status_code,
                    [status.HTTP_200_OK, status.HTTP_400_BAD_REQUEST],
                    f"Unexpected status {res.status_code} for {endpoint}?subject={vec!r}",
                )
                self.assertNotEqual(
                    res.status_code,
                    status.HTTP_500_INTERNAL_SERVER_ERROR,
                    f"500 Internal Server Error triggered for {endpoint}?subject={vec!r}",
                )
                if res.status_code == status.HTTP_200_OK:
                    self.assertEqual(
                        res.data.get("count"),
                        0,
                        f"Expected count 0 for {endpoint}?subject={vec!r}, got {res.data.get('count')}",
                    )
                    self.assertEqual(len(res.data.get("results", [])), 0)

    def test_books_and_notes_subject_various_invalid_uuid_shapes(self):
        """
        Test edge-case UUID string variations:
        - 35 chars
        - 37 chars
        - invalid hex chars (g-z)
        - non-existent random valid UUID
        All must return HTTP 200 OK with count 0 (NEVER HTTP 500).
        """
        invalid_shapes = [
            "12345",
            "00000000-0000-0000-0000-00000000000",
            "00000000-0000-0000-0000-0000000000000",
            "zzzzzzzz-zzzz-zzzz-zzzz-zzzzzzzzzzzz",
            "12345678-1234-1234-1234-12345678901z",
            str(uuid.uuid4()),  # Valid UUID, but doesn't exist in DB
        ]

        for shape in invalid_shapes:
            for endpoint in [self.books_url, self.notes_url]:
                res = self.non_raising_client.get(endpoint, {"subject": shape})
                self.assertEqual(
                    res.status_code,
                    status.HTTP_200_OK,
                    f"Expected 200 for {endpoint}?subject={shape!r}, got {res.status_code}",
                )
                self.assertEqual(
                    res.data.get("count"),
                    0,
                    f"Expected count 0 for {endpoint}?subject={shape!r}, got {res.data.get('count')}",
                )

    def test_books_and_notes_subject_whitespace_and_empty(self):
        """
        Whitespace and empty ?subject= should be treated safely by django-filter as unapplied filter,
        returning HTTP 200 OK, NEVER HTTP 500.
        """
        for val in ["", " ", "   "]:
            for endpoint in [self.books_url, self.notes_url]:
                res = self.non_raising_client.get(endpoint, {"subject": val})
                self.assertEqual(
                    res.status_code,
                    status.HTTP_200_OK,
                    f"Expected 200 for {endpoint}?subject={val!r}, got {res.status_code}",
                )

    def test_books_and_notes_subject_valid_uuid_filtering(self):
        """
        Verify that a legitimate UUID correctly filters records for that subject.
        """
        # Subject A has 3 books, Subject B has 1 book
        res_a = self.non_raising_client.get(f"{self.books_url}?subject={self.subject_a.id}")
        self.assertEqual(res_a.status_code, status.HTTP_200_OK)
        self.assertEqual(res_a.data.get("count"), 3)
        book_ids_a = {b["id"] for b in res_a.data.get("results", [])}
        self.assertIn(str(self.book_a_pdf.id), book_ids_a)
        self.assertIn(str(self.book_a_pdf_upload.id), book_ids_a)
        self.assertIn(str(self.book_a_epub.id), book_ids_a)
        self.assertNotIn(str(self.book_b_pdf.id), book_ids_a)

        res_b = self.non_raising_client.get(f"{self.books_url}?subject={self.subject_b.id}")
        self.assertEqual(res_b.status_code, status.HTTP_200_OK)
        self.assertEqual(res_b.data.get("count"), 1)
        self.assertEqual(res_b.data.get("results")[0]["id"], str(self.book_b_pdf.id))

        # Notes
        res_notes_a = self.non_raising_client.get(f"{self.notes_url}?subject={self.subject_a.id}")
        self.assertEqual(res_notes_a.status_code, status.HTTP_200_OK)
        self.assertEqual(res_notes_a.data.get("count"), 1)
        self.assertEqual(res_notes_a.data.get("results")[0]["id"], str(self.note_a_1.id))

    # =========================================================================
    # Task 2: Format Filtering on Books
    # =========================================================================

    def test_book_format_filter_pdf(self):
        """
        GET /api/v1/curriculum/books/?format=PDF MUST return HTTP 200 with filtered books (NOT HTTP 404).
        """
        res = self.non_raising_client.get(f"{self.books_url}?format=PDF")
        self.assertEqual(
            res.status_code,
            status.HTTP_200_OK,
            f"Expected HTTP 200 for ?format=PDF, got {res.status_code}: {res.content}",
        )
        self.assertEqual(res.data.get("count"), 3)  # book_a_pdf, book_a_pdf_upload, book_b_pdf
        result_ids = {b["id"] for b in res.data.get("results", [])}
        self.assertIn(str(self.book_a_pdf.id), result_ids)
        self.assertIn(str(self.book_a_pdf_upload.id), result_ids)
        self.assertIn(str(self.book_b_pdf.id), result_ids)
        self.assertNotIn(str(self.book_a_epub.id), result_ids)

    def test_book_format_filter_case_insensitivity(self):
        """
        Verify case-insensitivity: ?format=pdf and ?format=Pdf match stored 'PDF'.
        """
        for fmt in ["pdf", "Pdf", "pDf"]:
            res = self.non_raising_client.get(f"{self.books_url}?format={fmt}")
            self.assertEqual(res.status_code, status.HTTP_200_OK)
            self.assertEqual(res.data.get("count"), 3)

    def test_book_format_filter_epub(self):
        """
        Verify ?format=EPUB returns only EPUB books.
        """
        res = self.non_raising_client.get(f"{self.books_url}?format=EPUB")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data.get("count"), 1)
        self.assertEqual(res.data.get("results")[0]["id"], str(self.book_a_epub.id))

    def test_book_format_filter_drf_reserved_format_json(self):
        """
        Verify ?format=json is treated as a book format filter rather than DRF renderer suffix,
        returning HTTP 200 with count 0 (since no book has format='json') and NOT crashing.
        """
        res = self.non_raising_client.get(f"{self.books_url}?format=json")
        self.assertEqual(
            res.status_code,
            status.HTTP_200_OK,
            f"Expected HTTP 200 for ?format=json, got {res.status_code}",
        )
        self.assertEqual(res.data.get("count"), 0)

    def test_book_format_filter_sqli_resilience(self):
        """
        Verify format filter handles SQL injection strings gracefully.
        """
        sqli_vectors = [
            "' OR '1'='1",
            "1; DROP TABLE curriculum_book; --",
            "<script>alert(1)</script>",
        ]
        for vec in sqli_vectors:
            res = self.non_raising_client.get(self.books_url, {"format": vec})
            self.assertEqual(res.status_code, status.HTTP_200_OK)
            self.assertEqual(res.data.get("count"), 0)

    # =========================================================================
    # Task 3: Multi-Parameter Compound Filtering
    # =========================================================================

    def test_combined_subject_and_format_filtering(self):
        """
        Test combined query parameters:
        - subject=valid & format=PDF -> returns only PDF books of that subject
        - subject=not-a-uuid & format=PDF -> returns count 0
        - subject=valid & format=NON_EXISTENT -> returns count 0
        """
        # Subject A + PDF -> should match 2 books (book_a_pdf, book_a_pdf_upload), but NOT book_b_pdf
        res = self.non_raising_client.get(f"{self.books_url}?subject={self.subject_a.id}&format=PDF")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data.get("count"), 2)
        result_ids = {b["id"] for b in res.data.get("results", [])}
        self.assertIn(str(self.book_a_pdf.id), result_ids)
        self.assertIn(str(self.book_a_pdf_upload.id), result_ids)
        self.assertNotIn(str(self.book_b_pdf.id), result_ids)
        self.assertNotIn(str(self.book_a_epub.id), result_ids)

        # Subject B + PDF -> should match 1 book (book_b_pdf)
        res_b = self.non_raising_client.get(f"{self.books_url}?subject={self.subject_b.id}&format=PDF")
        self.assertEqual(res_b.status_code, status.HTTP_200_OK)
        self.assertEqual(res_b.data.get("count"), 1)
        self.assertEqual(res_b.data.get("results")[0]["id"], str(self.book_b_pdf.id))

        # Subject not-a-uuid + PDF -> 0 count
        res_invalid = self.non_raising_client.get(f"{self.books_url}?subject=not-a-uuid&format=PDF")
        self.assertEqual(res_invalid.status_code, status.HTTP_200_OK)
        self.assertEqual(res_invalid.data.get("count"), 0)

        # Subject A + Non-existent format -> 0 count
        res_none_fmt = self.non_raising_client.get(f"{self.books_url}?subject={self.subject_a.id}&format=NON_EXISTENT")
        self.assertEqual(res_none_fmt.status_code, status.HTTP_200_OK)
        self.assertEqual(res_none_fmt.data.get("count"), 0)
