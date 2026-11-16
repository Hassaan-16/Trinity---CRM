import json
import uuid
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from rest_framework import status

from project.curriculum.models import (
    Book,
    Note,
    Subject,
    SubjectCategory,
    SubjectStatus,
)
from project.curriculum.tests.base import BaseCurriculumTestCase


class CurriculumMilestone2ChallengerTestCase(BaseCurriculumTestCase):
    """
    Empirical Stress Harness for Milestone 2:
    Adversarially probe catalog querying, search, filtering, pagination boundaries,
    and 100% recertification omission across all REST API payloads.
    """

    # =========================================================================
    # 1. Category & Status Filtering
    # =========================================================================

    def test_probe_category_course_vs_module_filtering(self):
        """Empirically test ?category=course vs ?category=module filtering."""
        courses = [
            self.create_sample_subject(code=f"C-PROBE-{i}", category=SubjectCategory.COURSE)
            for i in range(1, 4)
        ]
        modules = [
            self.create_sample_subject(code=f"M-PROBE-{j}", category=SubjectCategory.MODULE)
            for j in range(1, 5)
        ]

        self.client.force_authenticate(user=self.student_user)

        # 1. Probe ?category=course
        res_course = self.client.get(f"{self.subjects_url}?category=course")
        self.assertEqual(res_course.status_code, status.HTTP_200_OK)
        course_items = res_course.data.get("results", [])
        self.assertEqual(len(course_items), 3)
        self.assertEqual(res_course.data.get("count"), 3)
        for item in course_items:
            self.assertEqual(item["category"], "course")
            self.assertTrue(item["code"].startswith("C-PROBE-"))

        # 2. Probe ?category=module
        res_module = self.client.get(f"{self.subjects_url}?category=module")
        self.assertEqual(res_module.status_code, status.HTTP_200_OK)
        module_items = res_module.data.get("results", [])
        self.assertEqual(len(module_items), 4)
        self.assertEqual(res_module.data.get("count"), 4)
        for item in module_items:
            self.assertEqual(item["category"], "module")
            self.assertTrue(item["code"].startswith("M-PROBE-"))

        # 3. Disjoint set assertion: No overlap between course and module results
        course_ids = {c["id"] for c in course_items}
        module_ids = {m["id"] for m in module_items}
        self.assertTrue(course_ids.isdisjoint(module_ids))

    def test_probe_status_active_vs_draft_filtering(self):
        """Empirically test ?status=Active vs ?status=Draft filtering."""
        self.create_sample_subject(code="PROBE-ACT-1", status=SubjectStatus.ACTIVE)
        self.create_sample_subject(code="PROBE-ACT-2", status=SubjectStatus.ACTIVE)
        self.create_sample_subject(code="PROBE-DFT-1", status=SubjectStatus.DRAFT)
        self.create_sample_subject(code="PROBE-ARC-1", status=SubjectStatus.ARCHIVED)

        self.client.force_authenticate(user=self.student_user)

        # 1. Probe ?status=Active
        res_active = self.client.get(f"{self.subjects_url}?status=Active")
        self.assertEqual(res_active.status_code, status.HTTP_200_OK)
        act_items = res_active.data.get("results", [])
        self.assertEqual(len(act_items), 2)
        self.assertTrue(all(x["status"] == "Active" for x in act_items))
        self.assertTrue(all(x["code"].startswith("PROBE-ACT-") for x in act_items))

        # 2. Probe ?status=Draft
        res_draft = self.client.get(f"{self.subjects_url}?status=Draft")
        self.assertEqual(res_draft.status_code, status.HTTP_200_OK)
        dft_items = res_draft.data.get("results", [])
        self.assertEqual(len(dft_items), 1)
        self.assertEqual(dft_items[0]["code"], "PROBE-DFT-1")
        self.assertEqual(dft_items[0]["status"], "Draft")

        # 3. Probe ?status=Archived
        res_arc = self.client.get(f"{self.subjects_url}?status=Archived")
        self.assertEqual(res_arc.status_code, status.HTTP_200_OK)
        arc_items = res_arc.data.get("results", [])
        self.assertEqual(len(arc_items), 1)
        self.assertEqual(arc_items[0]["code"], "PROBE-ARC-1")
        self.assertEqual(arc_items[0]["status"], "Archived")

    def test_probe_unexpected_filter_values_and_sqli_resilience(self):
        """
        Stress test Subject filter query parameters against arbitrary unexpected values and
        aggressive SQL injection vectors. All must return HTTP 200 with 0 count, NEVER 500.
        """
        self.create_sample_subject(code="SAFE-01", status=SubjectStatus.ACTIVE, category=SubjectCategory.COURSE)
        self.client.force_authenticate(user=self.student_user)

        malicious_vectors = [
            "' OR '1'='1",
            "' OR '1'='1' --",
            "\" OR \"\"=\"",
            "1; DROP TABLE curriculum_subject; --",
            "1' UNION SELECT null, null, null--",
            "'; EXEC sp_executesql N'SELECT 1'; --",
            "admin'--",
            "' OR sleep(5) --",
            "1; WAITFOR DELAY '0:0:5'--",
            "../../etc/passwd",
            "<script>alert(1)</script>",
            "RANDOM_NON_EXISTENT_VALUE_99999",
            "%00",
            "\x00",
        ]

        # Probe Subject filters (?category= and ?status=)
        for vector in malicious_vectors:
            for param in ["category", "status"]:
                response = self.client.get(self.subjects_url, {param: vector})
                # Must be 200 (or 400 for null-byte injection rejection), NEVER 500
                self.assertIn(
                    response.status_code,
                    [status.HTTP_200_OK, status.HTTP_400_BAD_REQUEST],
                    f"Vector failed with unexpected status {response.status_code} on parameter '{param}': {vector}",
                )
                self.assertNotEqual(
                    response.status_code,
                    status.HTTP_500_INTERNAL_SERVER_ERROR,
                    f"500 Internal Server Error triggered on parameter '{param}': {vector}",
                )
                if response.status_code == status.HTTP_200_OK:
                    self.assertEqual(
                        response.data.get("count", 0),
                        0,
                        f"Vector unexpectedly matched rows on parameter '{param}': {vector}",
                    )
                    self.assertEqual(len(response.data.get("results", [])), 0)

    def test_probe_book_and_note_subject_filter_non_uuid_vulnerability(self):
        """
        [ADVERSARIAL PROBE - REMEDIATED]
        Empirically probe ?subject=not-a-uuid on Book and Note endpoints:
        Verifies that querying ?subject=not-a-uuid is gracefully handled by returning
        HTTP 200 OK with count 0 (empty results), NEVER unhandled HTTP 500.
        """
        self.create_sample_subject(code="PROBE-SUBJ-UUID")
        from rest_framework.test import APIClient
        non_raising_client = APIClient(raise_request_exception=False)
        non_raising_client.force_authenticate(user=self.student_user)

        res_b = non_raising_client.get(f"{self.books_url}?subject=not-a-uuid")
        res_n = non_raising_client.get(f"{self.notes_url}?subject=not-a-uuid")

        self.assertEqual(res_b.status_code, status.HTTP_200_OK)
        self.assertEqual(res_b.data["count"], 0)
        self.assertEqual(res_n.status_code, status.HTTP_200_OK)
        self.assertEqual(res_n.data["count"], 0)

    def test_probe_book_format_filter_operability(self):
        """
        Empirically probe ?format=PDF on Book endpoint:
        Verifies that ?format= query parameter is not intercepted by DRF content negotiation
        as a renderer format suffix (which previously caused HTTP 404 Not Found),
        and correctly filters books by their format field.
        """
        subject = self.create_sample_subject(code="FORMAT-SUBJ-01")
        book_pdf_1 = self.create_sample_book(subject, title="Turbine Manual Vol 1", format="PDF")
        book_pdf_2 = self.create_sample_book(subject, title="Avionics Wiring Diagram", format="PDF (upload)")
        book_epub = self.create_sample_book(subject, title="Aviation History", format="EPUB")

        self.client.force_authenticate(user=self.student_user)

        # 1. Probe ?format=PDF (matches both 'PDF' and 'PDF (upload)' due to icontains lookup)
        res_pdf = self.client.get(f"{self.books_url}?format=PDF")
        self.assertEqual(res_pdf.status_code, status.HTTP_200_OK)
        pdf_items = res_pdf.data.get("results", [])
        self.assertEqual(res_pdf.data.get("count"), 2)
        pdf_ids = {b["id"] for b in pdf_items}
        self.assertIn(str(book_pdf_1.id), pdf_ids)
        self.assertIn(str(book_pdf_2.id), pdf_ids)
        self.assertNotIn(str(book_epub.id), pdf_ids)

        # 2. Probe ?format=EPUB
        res_epub = self.client.get(f"{self.books_url}?format=EPUB")
        self.assertEqual(res_epub.status_code, status.HTTP_200_OK)
        self.assertEqual(res_epub.data.get("count"), 1)
        self.assertEqual(res_epub.data.get("results")[0]["id"], str(book_epub.id))

        # 3. Probe non-existent format
        res_none = self.client.get(f"{self.books_url}?format=NON_EXISTENT_FORMAT")
        self.assertEqual(res_none.status_code, status.HTTP_200_OK)
        self.assertEqual(res_none.data.get("count"), 0)

    # =========================================================================
    # 2. Search & Ordering
    # =========================================================================

    def test_probe_search_against_code_title_and_description(self):
        """Empirically test search matches against code, title, and description fields."""
        s1 = self.create_sample_subject(
            code="AVIONIC-M13",
            title="Aircraft Systems and Fly-By-Wire",
            description="Complete autothrottle digital sensor integration.",
        )
        s2 = self.create_sample_subject(
            code="PROP-M17",
            title="Gas Turbine Engine Mechanics",
            description="Turbofan thrust reverser cascade vane systems.",
        )
        s3 = self.create_sample_subject(
            code="STRUCT-M06",
            title="Materials and Hardware",
            description="Titanium fasteners and composite bonding adhesives.",
        )

        self.client.force_authenticate(user=self.student_user)

        # 1. Search against code
        res_code = self.client.get(f"{self.subjects_url}?search=AVIONIC")
        self.assertEqual(res_code.status_code, status.HTTP_200_OK)
        results = res_code.data.get("results", [])
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["id"], str(s1.id))

        # 2. Search against title
        res_title = self.client.get(f"{self.subjects_url}?search=Gas Turbine")
        self.assertEqual(res_title.status_code, status.HTTP_200_OK)
        results = res_title.data.get("results", [])
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["id"], str(s2.id))

        # 3. Search against description
        res_desc = self.client.get(f"{self.subjects_url}?search=composite bonding")
        self.assertEqual(res_desc.status_code, status.HTTP_200_OK)
        results = res_desc.data.get("results", [])
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["id"], str(s3.id))

        # 4. Search case-insensitivity
        res_lower = self.client.get(f"{self.subjects_url}?search=fly-by-wire")
        res_upper = self.client.get(f"{self.subjects_url}?search=FLY-BY-WIRE")
        self.assertEqual(res_lower.data.get("count"), 1)
        self.assertEqual(res_upper.data.get("count"), 1)
        self.assertEqual(res_lower.data.get("results")[0]["id"], str(s1.id))

        # 5. Non-matching search returns empty results
        res_none = self.client.get(f"{self.subjects_url}?search=QUANTUM_HYPERDRIVE_404")
        self.assertEqual(res_none.status_code, status.HTTP_200_OK)
        self.assertEqual(res_none.data.get("count"), 0)

    def test_probe_ordering_by_price_code_and_created_at(self):
        """Empirically test ordering against price, code, and created_at (ascending & descending)."""
        s1 = self.create_sample_subject(code="ALPHA-01", price=Decimal("100.00"))
        s2 = self.create_sample_subject(code="BETA-02", price=Decimal("350.00"))
        s3 = self.create_sample_subject(code="GAMMA-03", price=Decimal("200.00"))

        self.client.force_authenticate(user=self.student_user)

        # 1. Ordering by price ascending
        res_price_asc = self.client.get(f"{self.subjects_url}?ordering=price")
        prices_asc = [Decimal(str(x["price"])) for x in res_price_asc.data.get("results", [])]
        self.assertEqual(prices_asc, [Decimal("100.00"), Decimal("200.00"), Decimal("350.00")])

        # 2. Ordering by price descending
        res_price_desc = self.client.get(f"{self.subjects_url}?ordering=-price")
        prices_desc = [Decimal(str(x["price"])) for x in res_price_desc.data.get("results", [])]
        self.assertEqual(prices_desc, [Decimal("350.00"), Decimal("200.00"), Decimal("100.00")])

        # 3. Ordering by code ascending
        res_code_asc = self.client.get(f"{self.subjects_url}?ordering=code")
        codes_asc = [x["code"] for x in res_code_asc.data.get("results", [])]
        self.assertEqual(codes_asc, ["ALPHA-01", "BETA-02", "GAMMA-03"])

        # 4. Ordering by code descending
        res_code_desc = self.client.get(f"{self.subjects_url}?ordering=-code")
        codes_desc = [x["code"] for x in res_code_desc.data.get("results", [])]
        self.assertEqual(codes_desc, ["GAMMA-03", "BETA-02", "ALPHA-01"])

        # 5. Ordering by created_at ascending and descending
        res_created_asc = self.client.get(f"{self.subjects_url}?ordering=created_at")
        ids_created_asc = [x["id"] for x in res_created_asc.data.get("results", [])]
        self.assertEqual(ids_created_asc, [str(s1.id), str(s2.id), str(s3.id)])

        res_created_desc = self.client.get(f"{self.subjects_url}?ordering=-created_at")
        ids_created_desc = [x["id"] for x in res_created_desc.data.get("results", [])]
        self.assertEqual(ids_created_desc, [str(s3.id), str(s2.id), str(s1.id)])

    # =========================================================================
    # 3. Pagination & Boundary Limits
    # =========================================================================

    def test_probe_default_page_size_is_50(self):
        """Empirically test that default page size is 50."""
        # Create 55 subjects
        for i in range(1, 56):
            self.create_sample_subject(code=f"PAGE-SUBJ-{i:03d}")

        self.client.force_authenticate(user=self.student_user)

        # Page 1
        res_p1 = self.client.get(self.subjects_url)
        self.assertEqual(res_p1.status_code, status.HTTP_200_OK)
        self.assertEqual(res_p1.data.get("count"), 55)
        results_p1 = res_p1.data.get("results", [])
        self.assertEqual(len(results_p1), 50, "Default page size must be exactly 50!")
        self.assertIsNotNone(res_p1.data.get("next"))
        self.assertIn("page=2", res_p1.data.get("next"))
        self.assertIsNone(res_p1.data.get("previous"))

        # Page 2
        res_p2 = self.client.get(res_p1.data.get("next"))
        self.assertEqual(res_p2.status_code, status.HTTP_200_OK)
        results_p2 = res_p2.data.get("results", [])
        self.assertEqual(len(results_p2), 5)
        self.assertIsNone(res_p2.data.get("next"))
        self.assertIsNotNone(res_p2.data.get("previous"))

    def test_probe_out_of_bounds_page_returns_404(self):
        """Out of bounds page (?page=999) must return HTTP 404 Not Found."""
        self.create_sample_subject(code="OUT-OF-BOUNDS-01")
        self.client.force_authenticate(user=self.student_user)

        res_999 = self.client.get(f"{self.subjects_url}?page=999")
        self.assertEqual(
            res_999.status_code,
            status.HTTP_404_NOT_FOUND,
            f"Expected 404 for ?page=999, got {res_999.status_code}",
        )

        # Other boundary page values
        for invalid_page in ["0", "-1", "-999", "abc", "999999999"]:
            res = self.client.get(f"{self.subjects_url}?page={invalid_page}")
            self.assertEqual(
                res.status_code,
                status.HTTP_404_NOT_FOUND,
                f"Expected 404 for ?page={invalid_page}, got {res.status_code}",
            )

    def test_probe_malformed_uuid_parameters_return_404_not_500(self):
        """Malformed UUID parameters across all detail and nested endpoints must return 404, NEVER 500."""
        self.client.force_authenticate(user=self.student_user)

        malformed_slugs = [
            "not-a-uuid",
            "12345",
            "invalid-uuid-format-here",
            "99b988a6-316e-4ecc-9b26-bb3abd22c7eZ",  # Invalid char Z
            "00000000-0000-0000-0000-00000000000",   # 35 chars
            "00000000-0000-0000-0000-0000000000000", # 37 chars
            "../../etc/shadow",
            "%20",
        ]

        endpoints_to_test = [
            # Subjects
            lambda slug: f"{self.subjects_url}{slug}/",
            lambda slug: f"{self.subjects_url}{slug}/books/",
            lambda slug: f"{self.subjects_url}{slug}/notes/",
            # Books
            lambda slug: f"{self.books_url}{slug}/",
            lambda slug: f"{self.books_url}{slug}/view/",
            # Notes
            lambda slug: f"{self.notes_url}{slug}/",
        ]

        for slug in malformed_slugs:
            for get_url in endpoints_to_test:
                url = get_url(slug)
                res = self.client.get(url)
                self.assertEqual(
                    res.status_code,
                    status.HTTP_404_NOT_FOUND,
                    f"Malformed UUID '{slug}' at '{url}' returned {res.status_code} instead of 404!",
                )

        # Admin mutating calls with malformed UUIDs
        self.client.force_authenticate(user=self.admin_user)
        admin_mutations = [
            ("put", f"{self.subjects_url}not-a-uuid/", {"title": "X"}),
            ("patch", f"{self.subjects_url}not-a-uuid/", {"title": "X"}),
            ("delete", f"{self.subjects_url}not-a-uuid/", None),
            ("put", f"{self.books_url}not-a-uuid/", {"title": "X"}),
            ("delete", f"{self.books_url}not-a-uuid/", None),
            ("delete", f"{self.notes_url}not-a-uuid/", None),
        ]
        for method, url, data in admin_mutations:
            caller = getattr(self.client, method)
            res = caller(url, data, format="json") if data is not None else caller(url)
            self.assertEqual(
                res.status_code,
                status.HTTP_404_NOT_FOUND,
                f"Admin {method.upper()} to '{url}' returned {res.status_code} instead of 404!",
            )

    # =========================================================================
    # 4. Recertification Decontamination Verification
    # =========================================================================

    def test_probe_recertification_strict_omission_across_all_payloads(self):
        """
        Deep inspection of all catalog endpoints (list, detail, nested) to verify
        that recertification terms are 100% purged from all keys and values.
        """
        subject = self.create_sample_subject(code="DECONTAM-01", title="Decontamination Subject")
        book = self.create_sample_book(subject, title="Safety Manual")
        note = self.create_sample_note(subject, title="Emergency Procedures", order=1)

        self.client.force_authenticate(user=self.student_user)

        banned_terms = [
            "last_certified",
            "recertification_interval_months",
            "recertification_status",
            "recertification",
            "recert",
            "certified",
        ]

        def assert_no_banned_terms(data, context_name):
            if isinstance(data, dict):
                for k, v in data.items():
                    k_lower = str(k).lower()
                    for term in banned_terms:
                        self.assertNotIn(
                            term,
                            k_lower,
                            f"Banned recertification term '{term}' found in dictionary key '{k}' at {context_name}!",
                        )
                    assert_no_banned_terms(v, f"{context_name}.{k}")
            elif isinstance(data, list):
                for idx, item in enumerate(data):
                    assert_no_banned_terms(item, f"{context_name}[{idx}]")
            elif isinstance(data, str):
                val_lower = data.lower()
                for term in banned_terms:
                    self.assertNotIn(
                        term,
                        val_lower,
                        f"Banned recertification term '{term}' found in value '{data}' at {context_name}!",
                    )

        # 1. Subject list endpoint
        res_subj_list = self.client.get(self.subjects_url)
        self.assertEqual(res_subj_list.status_code, status.HTTP_200_OK)
        assert_no_banned_terms(res_subj_list.data, "GET /subjects/")

        # 2. Subject detail endpoint (nested books and notes)
        res_subj_detail = self.client.get(f"{self.subjects_url}{subject.id}/")
        self.assertEqual(res_subj_detail.status_code, status.HTTP_200_OK)
        assert_no_banned_terms(res_subj_detail.data, f"GET /subjects/{subject.id}/")

        # 3. Book list endpoint
        res_book_list = self.client.get(self.books_url)
        self.assertEqual(res_book_list.status_code, status.HTTP_200_OK)
        assert_no_banned_terms(res_book_list.data, "GET /books/")

        # 4. Book detail endpoint
        res_book_detail = self.client.get(f"{self.books_url}{book.id}/")
        self.assertEqual(res_book_detail.status_code, status.HTTP_200_OK)
        assert_no_banned_terms(res_book_detail.data, f"GET /books/{book.id}/")

        # 5. Note list endpoint
        res_note_list = self.client.get(self.notes_url)
        self.assertEqual(res_note_list.status_code, status.HTTP_200_OK)
        assert_no_banned_terms(res_note_list.data, "GET /notes/")

        # 6. Note detail endpoint
        res_note_detail = self.client.get(f"{self.notes_url}{note.id}/")
        self.assertEqual(res_note_detail.status_code, status.HTTP_200_OK)
        assert_no_banned_terms(res_note_detail.data, f"GET /notes/{note.id}/")

        # 7. Nested books endpoint
        res_nested_books = self.client.get(f"{self.subjects_url}{subject.id}/books/")
        self.assertEqual(res_nested_books.status_code, status.HTTP_200_OK)
        assert_no_banned_terms(res_nested_books.data, f"GET /subjects/{subject.id}/books/")

        # 8. Nested notes endpoint
        res_nested_notes = self.client.get(f"{self.subjects_url}{subject.id}/notes/")
        self.assertEqual(res_nested_notes.status_code, status.HTTP_200_OK)
        assert_no_banned_terms(res_nested_notes.data, f"GET /subjects/{subject.id}/notes/")

        # 9. Root scaffold endpoint
        res_root = self.client.get(self.root_url)
        self.assertEqual(res_root.status_code, status.HTTP_200_OK)
        assert_no_banned_terms(res_root.data, "GET /curriculum/ (root)")

    # =========================================================================
    # 5. View-Only Book Streaming & Download Prohibition
    # =========================================================================

    def test_probe_view_only_streaming_and_download_prohibition(self):
        """Empirically test inline streaming headers and total absence of download routes."""
        subject = self.create_sample_subject(code="VO-SUBJ-01")
        book = self.create_sample_book(subject, title="Turbine Aerodynamics Standard Manual")

        self.client.force_authenticate(user=self.student_user)

        # 1. Inline stream probe
        res_view = self.client.get(f"{self.books_url}{book.id}/view/")
        self.assertEqual(res_view.status_code, status.HTTP_200_OK)
        self.assertEqual(res_view["Content-Type"], "application/pdf")
        disposition = res_view.get("Content-Disposition", "")
        self.assertTrue(disposition.startswith("inline"))
        self.assertNotIn("attachment", disposition.lower())

        # 2. Download route returns 404
        res_download = self.client.get(f"{self.books_url}{book.id}/download/")
        self.assertEqual(res_download.status_code, status.HTTP_404_NOT_FOUND)

        # 3. Mutating methods on /view/ return 403 Forbidden for students, and 405 Method Not Allowed for admins
        for method in ["post", "put", "patch", "delete"]:
            caller = getattr(self.client, method)
            res_bad_method_student = caller(f"{self.books_url}{book.id}/view/")
            self.assertEqual(
                res_bad_method_student.status_code,
                status.HTTP_403_FORBIDDEN,
                f"Student mutating {method.upper()} to /view/ should return 403",
            )

        self.client.force_authenticate(user=self.admin_user)
        for method in ["post", "put", "patch", "delete"]:
            caller = getattr(self.client, method)
            res_bad_method_admin = caller(f"{self.books_url}{book.id}/view/")
            self.assertEqual(
                res_bad_method_admin.status_code,
                status.HTTP_405_METHOD_NOT_ALLOWED,
                f"Admin mutating {method.upper()} to /view/ should return 405",
            )
