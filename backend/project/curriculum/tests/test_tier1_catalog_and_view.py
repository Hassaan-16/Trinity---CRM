from decimal import Decimal
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework import status

from project.curriculum.models import Book, SubjectCategory, SubjectStatus
from project.curriculum.tests.base import BaseCurriculumTestCase


class CurriculumTier1CatalogAndViewTestCase(BaseCurriculumTestCase):
    """Catalog listing, filtering, search, ordering, and View-Only Book streaming per R2 & R3."""

    def test_subject_list_endpoint_payload_structure(self):
        """Subject list serializer provides expected attributes and strictly omits recertification data."""
        subject = self.create_sample_subject(code="PART66-M01", title="Module 1: Mathematics")
        self.client.force_authenticate(user=self.student_user)

        response = self.client.get(self.subjects_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        results = response.data if isinstance(response.data, list) else response.data.get("results", [])
        self.assertGreaterEqual(len(results), 1)

        item = next(x for x in results if x["code"] == "PART66-M01")
        expected_fields = [
            "id", "code", "title", "category", "subcategory",
            "description", "price", "duration", "status", "icon",
            "books_count", "notes_count", "created_at", "updated_at",
        ]
        for field in expected_fields:
            self.assertIn(field, item, f"Expected serializer field '{field}' missing!")

        # STRICT ASSERTION: Zero recertification attributes in payload
        for key in item.keys():
            self.assertNotIn("recert", key.lower())
            self.assertNotIn("certified", key.lower())

    def test_category_filtering_course_vs_module(self):
        """Category query parameter isolates Part-145 courses from Part-66 modules."""
        for i in range(1, 4):
            self.create_sample_subject(code=f"COURSE-{i}", category=SubjectCategory.COURSE)
        for j in range(1, 5):
            self.create_sample_subject(code=f"MODULE-{j}", category=SubjectCategory.MODULE)

        self.client.force_authenticate(user=self.student_user)

        # Filter course
        course_res = self.client.get(f"{self.subjects_url}?category=course")
        self.assertEqual(course_res.status_code, status.HTTP_200_OK)
        course_results = course_res.data if isinstance(course_res.data, list) else course_res.data.get("results", [])
        self.assertEqual(len(course_results), 3)
        self.assertTrue(all(c["category"] == "course" for c in course_results))

        # Filter module
        module_res = self.client.get(f"{self.subjects_url}?category=module")
        self.assertEqual(module_res.status_code, status.HTTP_200_OK)
        module_results = module_res.data if isinstance(module_res.data, list) else module_res.data.get("results", [])
        self.assertEqual(len(module_results), 4)
        self.assertTrue(all(m["category"] == "module" for m in module_results))

    def test_status_filtering_active_vs_draft(self):
        """Filter subjects by lifecycle status."""
        self.create_sample_subject(code="ACT-01", status=SubjectStatus.ACTIVE)
        self.create_sample_subject(code="DFT-01", status=SubjectStatus.DRAFT)

        self.client.force_authenticate(user=self.student_user)

        res_active = self.client.get(f"{self.subjects_url}?status=Active")
        self.assertEqual(res_active.status_code, status.HTTP_200_OK)
        active_items = res_active.data if isinstance(res_active.data, list) else res_active.data.get("results", [])
        self.assertTrue(all(item["status"] == "Active" for item in active_items))
        self.assertTrue(any(item["code"] == "ACT-01" for item in active_items))
        self.assertFalse(any(item["code"] == "DFT-01" for item in active_items))

    def test_search_query_handling(self):
        """Search across code, title, and description."""
        self.create_sample_subject(
            code="PART66-M13",
            title="Aircraft Aerodynamics, Structures and Systems (Avionic)",
            description="Complex autothrottle and fly-by-wire avionics.",
        )
        self.create_sample_subject(
            code="PART66-M01",
            title="Module 1: Mathematics",
            description="Algebra and geometry.",
        )

        self.client.force_authenticate(user=self.student_user)

        # Search by code
        res_code = self.client.get(f"{self.subjects_url}?search=M13")
        results = res_code.data if isinstance(res_code.data, list) else res_code.data.get("results", [])
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["code"], "PART66-M13")

        # Search by description keyword
        res_desc = self.client.get(f"{self.subjects_url}?search=autothrottle")
        results_desc = res_desc.data if isinstance(res_desc.data, list) else res_desc.data.get("results", [])
        self.assertEqual(len(results_desc), 1)
        self.assertEqual(results_desc[0]["code"], "PART66-M13")

    def test_ordering_by_price_and_code(self):
        """Ascending and descending ordering parameters."""
        self.create_sample_subject(code="SUBJ-A", price=Decimal("150.00"))
        self.create_sample_subject(code="SUBJ-B", price=Decimal("350.00"))
        self.create_sample_subject(code="SUBJ-C", price=Decimal("250.00"))

        self.client.force_authenticate(user=self.student_user)

        # Ascending price
        res_asc = self.client.get(f"{self.subjects_url}?ordering=price")
        items_asc = res_asc.data if isinstance(res_asc.data, list) else res_asc.data.get("results", [])
        prices_asc = [Decimal(str(x["price"])) for x in items_asc]
        self.assertEqual(prices_asc, sorted(prices_asc))

        # Descending price
        res_desc = self.client.get(f"{self.subjects_url}?ordering=-price")
        items_desc = res_desc.data if isinstance(res_desc.data, list) else res_desc.data.get("results", [])
        prices_desc = [Decimal(str(x["price"])) for x in items_desc]
        self.assertEqual(prices_desc, sorted(prices_desc, reverse=True))

    def test_subject_detail_endpoint_with_nested_assets(self):
        """GET /subjects/{id}/ returns subject detail containing nested books and notes."""
        subject = self.create_sample_subject()
        book = self.create_sample_book(subject, title="Avionics Manual")
        note = self.create_sample_note(subject, title="Radar Fundamentals")

        self.client.force_authenticate(user=self.student_user)

        response = self.client.get(f"{self.subjects_url}{subject.id}/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.data

        self.assertEqual(data["code"], subject.code)
        self.assertIn("books", data)
        self.assertIn("notes", data)
        self.assertEqual(len(data["books"]), 1)
        self.assertEqual(len(data["notes"]), 1)
        self.assertEqual(data["books"][0]["title"], "Avionics Manual")
        self.assertEqual(data["notes"][0]["title"], "Radar Fundamentals")

    def test_book_view_streaming_inline_disposition(self):
        """View-Only Book streaming returns FileResponse with Content-Disposition inline."""
        subject = self.create_sample_subject()
        book = self.create_sample_book(subject, title="EWIS Inspection Standard")

        self.client.force_authenticate(user=self.student_user)
        view_url = f"{self.books_url}{book.id}/view/"

        response = self.client.get(view_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response["Content-Type"], "application/pdf")

        disposition = response.get("Content-Disposition", "")
        self.assertIn("inline", disposition)
        self.assertIn("sample_manual.pdf", disposition)

    def test_book_view_strict_omission_of_attachment_disposition(self):
        """Header Content-Disposition MUST NOT contain 'attachment' per R2."""
        subject = self.create_sample_subject()
        book = self.create_sample_book(subject)

        # Student role check
        self.client.force_authenticate(user=self.student_user)
        res_student = self.client.get(f"{self.books_url}{book.id}/view/")
        self.assertEqual(res_student.status_code, status.HTTP_200_OK)
        disposition_student = res_student.get("Content-Disposition", "")
        self.assertNotIn("attachment", disposition_student.lower(), "Security violation: 'attachment' disposition found!")

        # Admin role check
        self.client.force_authenticate(user=self.admin_user)
        res_admin = self.client.get(f"{self.books_url}{book.id}/view/")
        self.assertEqual(res_admin.status_code, status.HTTP_200_OK)
        disposition_admin = res_admin.get("Content-Disposition", "")
        self.assertNotIn("attachment", disposition_admin.lower(), "Security violation: 'attachment' disposition found!")

    def test_absence_of_download_endpoints_and_urls(self):
        """Verify zero download routes exist and serializers omit download_url."""
        subject = self.create_sample_subject()
        book = self.create_sample_book(subject)

        self.client.force_authenticate(user=self.student_user)

        # 1. Nonexistent download route returns 404
        download_url = f"{self.books_url}{book.id}/download/"
        res_route = self.client.get(download_url)
        self.assertEqual(res_route.status_code, status.HTTP_404_NOT_FOUND, "Security violation: /download/ endpoint exists!")

        # 2. Book Detail Serializer inspection
        detail_res = self.client.get(f"{self.books_url}{book.id}/")
        self.assertEqual(detail_res.status_code, status.HTTP_200_OK)
        self.assertIn("view_url", detail_res.data)
        self.assertNotIn("download_url", detail_res.data)
        self.assertNotIn("download", detail_res.data)

    def test_admin_and_student_both_have_view_access(self):
        """Both authenticated roles (student and admin) can view technical books."""
        subject = self.create_sample_subject()
        book = self.create_sample_book(subject)
        view_url = f"{self.books_url}{book.id}/view/"

        # Student
        self.client.force_authenticate(user=self.student_user)
        self.assertEqual(self.client.get(view_url).status_code, status.HTTP_200_OK)

        # Admin
        self.client.force_authenticate(user=self.admin_user)
        self.assertEqual(self.client.get(view_url).status_code, status.HTTP_200_OK)

    def test_view_url_resolution_matches_view_endpoint(self):
        """Serializer field view_url matches canonical /api/v1/curriculum/books/{id}/view/."""
        subject = self.create_sample_subject()
        book = self.create_sample_book(subject)

        self.client.force_authenticate(user=self.student_user)
        res = self.client.get(f"{self.books_url}{book.id}/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res.data["view_url"], f"/api/v1/curriculum/books/{book.id}/view/")
