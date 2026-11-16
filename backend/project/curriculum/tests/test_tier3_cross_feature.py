import io
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from rest_framework import status

from project.curriculum.models import Book, Note, Subject, SubjectCategory
from project.curriculum.tests.base import BaseCurriculumTestCase


class CurriculumTier3CrossFeatureTestCase(BaseCurriculumTestCase):
    """Cross-feature composite flows per e2e_explorer_r1_3 blueprints."""

    def test_student_catalog_browse_filter_inspect_view_book_inline(self):
        """TC-T3-01: Multi-step student flow: browse -> filter -> inspect -> stream inline."""
        call_command("seed_curriculum", stdout=io.StringIO())
        self.client.force_authenticate(user=self.student_user)

        # 1. Browse courses
        res_catalog = self.client.get(f"{self.subjects_url}?category=course")
        self.assertEqual(res_catalog.status_code, status.HTTP_200_OK)
        results = res_catalog.data if isinstance(res_catalog.data, list) else res_catalog.data.get("results", [])
        self.assertEqual(len(results), 6)

        # 2. Filter for EASA-SMS-HF
        sms_course = next((c for c in results if c["code"] == "EASA-SMS-HF"), None)
        self.assertIsNotNone(sms_course)
        self.assertEqual(sms_course["price"], "349.00")

        # 3. Retrieve detail
        res_detail = self.client.get(f"{self.subjects_url}{sms_course['id']}/")
        self.assertEqual(res_detail.status_code, status.HTTP_200_OK)
        self.assertIn("books", res_detail.data)
        self.assertIn("notes", res_detail.data)
        self.assertGreaterEqual(len(res_detail.data["books"]), 1)

        # Attach real dummy file to first book for streaming
        book_data = res_detail.data["books"][0]
        book = Book.objects.get(id=book_data["id"])
        dummy_pdf = SimpleUploadedFile(book.file_name or "test.pdf", b"%PDF-1.4 sample content", content_type="application/pdf")
        book.file = dummy_pdf
        book.save()

        # 4. Stream book inline
        res_stream = self.client.get(f"{self.books_url}{book.id}/view/")
        self.assertEqual(res_stream.status_code, status.HTTP_200_OK)
        self.assertEqual(res_stream["Content-Type"], "application/pdf")
        disposition = res_stream.get("Content-Disposition", "")
        self.assertTrue(disposition.startswith("inline"))
        self.assertNotIn("attachment", disposition.lower())
        self.assertNotIn("download_url", book_data)

    def test_admin_seed_database_update_pricing_verify_note_order(self):
        """TC-T3-02: Admin seeds DB -> updates subject price -> notes sequence remains stable."""
        call_command("seed_curriculum", stdout=io.StringIO())
        self.client.force_authenticate(user=self.admin_user)

        subject = Subject.objects.get(code="PART66-M01")
        initial_notes_count = subject.notes.count()

        # Update price via PATCH
        res_patch = self.client.patch(
            f"{self.subjects_url}{subject.id}/",
            {"price": "229.00"},
            format="json",
        )
        self.assertEqual(res_patch.status_code, status.HTTP_200_OK)
        self.assertEqual(res_patch.data["price"], "229.00")

        # Verify DB persistence
        subject.refresh_from_db()
        self.assertEqual(subject.price, Decimal("229.00"))

        # Verify note order sequence
        res_detail = self.client.get(f"{self.subjects_url}{subject.id}/")
        notes = res_detail.data.get("notes", [])
        self.assertEqual(len(notes), initial_notes_count)
        orders = [n["order"] for n in notes]
        self.assertEqual(orders, sorted(orders))

    def test_nested_route_vs_filtered_queryset_parity_books_and_notes(self):
        """TC-T3-03 & TC-T3-04: Parity between nested routes and query parameter routes."""
        call_command("seed_curriculum", stdout=io.StringIO())
        self.client.force_authenticate(user=self.student_user)
        subject = Subject.objects.get(code="EASA-SMS-HF")

        # Books parity
        res_nested_b = self.client.get(f"{self.subjects_url}{subject.id}/books/")
        res_direct_b = self.client.get(f"{self.books_url}?subject={subject.id}")
        self.assertEqual(res_nested_b.status_code, status.HTTP_200_OK)
        self.assertEqual(res_direct_b.status_code, status.HTTP_200_OK)

        books_nested = res_nested_b.data if isinstance(res_nested_b.data, list) else res_nested_b.data.get("results", [])
        books_direct = res_direct_b.data if isinstance(res_direct_b.data, list) else res_direct_b.data.get("results", [])
        self.assertEqual({b["id"] for b in books_nested}, {b["id"] for b in books_direct})

        # Notes parity
        res_nested_n = self.client.get(f"{self.subjects_url}{subject.id}/notes/")
        res_direct_n = self.client.get(f"{self.notes_url}?subject={subject.id}")
        self.assertEqual(res_nested_n.status_code, status.HTTP_200_OK)
        self.assertEqual(res_direct_n.status_code, status.HTTP_200_OK)

        notes_nested = res_nested_n.data if isinstance(res_nested_n.data, list) else res_nested_n.data.get("results", [])
        notes_direct = res_direct_n.data if isinstance(res_direct_n.data, list) else res_direct_n.data.get("results", [])
        self.assertEqual([n["id"] for n in notes_nested], [n["id"] for n in notes_direct])

    def test_cross_role_security_boundary_enforcement(self):
        """TC-T3-05: RBAC security boundaries: unauthenticated 401, student 403, admin 204."""
        subject = Subject.objects.create(
            code="SEC-TEST-01",
            title="Security Subject",
            category=SubjectCategory.COURSE,
            price=Decimal("100.00"),
        )
        dummy_pdf = SimpleUploadedFile("sec.pdf", b"%PDF-1.4 sec", content_type="application/pdf")
        book = Book.objects.create(subject=subject, title="Sec Book", file=dummy_pdf, file_name="sec.pdf")
        note = Note.objects.create(subject=subject, title="Sec Note", content="Secret note", order=0)

        # 1. Anonymous stream attempt -> 401
        self.client.force_authenticate(user=None)
        res_unauth = self.client.get(f"{self.books_url}{book.id}/view/")
        self.assertEqual(res_unauth.status_code, status.HTTP_401_UNAUTHORIZED)

        # 2. Student delete note attempt -> 403
        self.client.force_authenticate(user=self.student_user)
        res_student_del = self.client.delete(f"{self.notes_url}{note.id}/")
        self.assertEqual(res_student_del.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(Note.objects.filter(id=note.id).exists())

        # 3. Student delete book attempt -> 403
        res_student_del_b = self.client.delete(f"{self.books_url}{book.id}/")
        self.assertEqual(res_student_del_b.status_code, status.HTTP_403_FORBIDDEN)

        # 4. Admin delete note -> 204
        self.client.force_authenticate(user=self.admin_user)
        res_admin_del = self.client.delete(f"{self.notes_url}{note.id}/")
        self.assertEqual(res_admin_del.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Note.objects.filter(id=note.id).exists())

    def test_admin_book_upload_to_student_stream_lifecycle(self):
        """TC-T3-06: Admin uploads book -> Student views inline -> Admin deletes book -> Stream returns 404."""
        subject = Subject.objects.create(
            code="LIFECYCLE-01",
            title="Lifecycle Course",
            category=SubjectCategory.COURSE,
            price=Decimal("150.00"),
        )
        self.client.force_authenticate(user=self.admin_user)
        pdf_content = b"%PDF-1.4 technical manual binary stream data"
        pdf_file = SimpleUploadedFile("cf34_manual.pdf", pdf_content, content_type="application/pdf")

        # Admin creates book
        res_upload = self.client.post(
            self.books_url,
            {
                "subject": str(subject.id),
                "title": "CF34 Engine Manual",
                "format": "PDF (upload)",
                "file": pdf_file,
                "file_name": "cf34_manual.pdf",
                "file_size": "15.0 MB",
                "pages": 180,
            },
            format="multipart",
        )
        self.assertEqual(res_upload.status_code, status.HTTP_201_CREATED)
        book_id = res_upload.data["id"]

        # Student accesses stream
        self.client.force_authenticate(user=self.student_user)
        res_stream = self.client.get(f"{self.books_url}{book_id}/view/")
        self.assertEqual(res_stream.status_code, status.HTTP_200_OK)
        self.assertEqual(res_stream["Content-Type"], "application/pdf")

        # Admin deletes book
        self.client.force_authenticate(user=self.admin_user)
        res_del = self.client.delete(f"{self.books_url}{book_id}/")
        self.assertEqual(res_del.status_code, status.HTTP_204_NO_CONTENT)

        # Student tries stream again -> 404
        self.client.force_authenticate(user=self.student_user)
        res_stream_after = self.client.get(f"{self.books_url}{book_id}/view/")
        self.assertEqual(res_stream_after.status_code, status.HTTP_404_NOT_FOUND)

    def test_cascade_deletion_nested_endpoint_integrity(self):
        """TC-T3-07: Deleting subject cascades to books/notes and nested endpoints return 404."""
        self.client.force_authenticate(user=self.admin_user)
        subject = Subject.objects.create(
            code="CASCADE-01",
            title="Cascade Subject",
            category=SubjectCategory.COURSE,
            price=Decimal("200.00"),
        )
        b1 = Book.objects.create(subject=subject, title="Cascade Book 1")
        n1 = Note.objects.create(subject=subject, title="Cascade Note 1", content="Text", order=0)

        # Admin deletes subject
        res_del = self.client.delete(f"{self.subjects_url}{subject.id}/")
        self.assertEqual(res_del.status_code, status.HTTP_204_NO_CONTENT)

        # Nested endpoints return 404
        self.assertEqual(self.client.get(f"{self.subjects_url}{subject.id}/books/").status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.client.get(f"{self.subjects_url}{subject.id}/notes/").status_code, status.HTTP_404_NOT_FOUND)

        # Direct endpoints return 404
        self.assertEqual(self.client.get(f"{self.books_url}{b1.id}/").status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.client.get(f"{self.notes_url}{n1.id}/").status_code, status.HTTP_404_NOT_FOUND)

        # Database cascade verification
        self.assertFalse(Book.objects.filter(id=b1.id).exists())
        self.assertFalse(Note.objects.filter(id=n1.id).exists())

    def test_multi_parameter_catalog_filter_composition(self):
        """TC-T3-08: Query parameter matrix: category + search + ordering composition."""
        call_command("seed_curriculum", stdout=io.StringIO())
        self.client.force_authenticate(user=self.student_user)

        # Category = module + search = Aerodynamics -> returns 4 modules (M08, M11, M12, M13)
        res1 = self.client.get(f"{self.subjects_url}?category=module&search=Aerodynamics")
        results1 = res1.data if isinstance(res1.data, list) else res1.data.get("results", [])
        self.assertEqual(len(results1), 4)
        for s in results1:
            self.assertEqual(s["category"], "module")

        # Category = course + search = Aerodynamics -> 0 matches
        res2 = self.client.get(f"{self.subjects_url}?category=course&search=Aerodynamics")
        results2 = res2.data if isinstance(res2.data, list) else res2.data.get("results", [])
        self.assertEqual(len(results2), 0)

        # Category = course + ordering = -price -> highest price first
        res3 = self.client.get(f"{self.subjects_url}?category=course&ordering=-price")
        results3 = res3.data if isinstance(res3.data, list) else res3.data.get("results", [])
        prices = [float(s["price"]) for s in results3]
        self.assertEqual(prices, sorted(prices, reverse=True))
