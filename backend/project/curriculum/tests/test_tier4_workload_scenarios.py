import io
import re
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from rest_framework import status

from project.curriculum.models import Book, Note, Subject
from project.curriculum.tests.base import BaseCurriculumTestCase


class CurriculumTier4WorkloadScenariosTestCase(BaseCurriculumTestCase):
    """Real-world aviation scenarios per e2e_explorer_r1_3 blueprints."""

    def test_scenario_1_part145_technician_onboarding_workflow(self):
        """TC-T4-SC01: EASA Part-145 Maintenance Technician Onboarding (SMS-HF, FTS Phase 2, EWIS)."""
        call_command("seed_curriculum", stdout=io.StringIO())
        self.client.force_authenticate(user=self.student_user)

        # 1. Technician queries course catalog
        res_cat = self.client.get(f"{self.subjects_url}?category=course")
        self.assertEqual(res_cat.status_code, status.HTTP_200_OK)
        courses = res_cat.data if isinstance(res_cat.data, list) else res_cat.data.get("results", [])
        self.assertEqual(len(courses), 6)

        # 2. Verify presence and parameters of mandatory trio
        sms_course = next((c for c in courses if c["code"] == "EASA-SMS-HF"), None)
        fts_course = next((c for c in courses if c["code"] == "EASA-FTS-PH2"), None)
        ewis_course = next((c for c in courses if c["code"] == "EASA-EWIS-TG"), None)

        self.assertIsNotNone(sms_course)
        self.assertIsNotNone(fts_course)
        self.assertIsNotNone(ewis_course)

        self.assertEqual(sms_course["price"], "349.00")
        self.assertEqual(fts_course["price"], "249.00")
        self.assertEqual(ewis_course["price"], "249.00")

        # Duration & Package Cost Assertions
        durations = [int(re.search(r"\d+", c["duration"]).group()) for c in (sms_course, fts_course, ewis_course)]
        self.assertEqual(sum(durations), 54)  # 28 + 12 + 14 = 54 Hours
        package_cost = sum(Decimal(c["price"]) for c in (sms_course, fts_course, ewis_course))
        self.assertEqual(package_cost, Decimal("847.00"))

        # 3. Inspect SMS-HF Detail (books & notes)
        res_sms = self.client.get(f"{self.subjects_url}{sms_course['id']}/")
        self.assertEqual(res_sms.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res_sms.data["books"]), 2)
        self.assertEqual(len(res_sms.data["notes"]), 2)

        note_titles = [n["title"] for n in res_sms.data["notes"]]
        self.assertIn("The 4 Pillars of ICAO Safety Management", note_titles)
        self.assertIn("The Dirty Dozen & Just Culture in Hangar Operations", note_titles)

        # 4. View-Only Inline Stream Check
        book_id = res_sms.data["books"][0]["id"]
        book = Book.objects.get(id=book_id)
        book.file = SimpleUploadedFile("sms_manual.pdf", b"%PDF-1.4 sms syllabus", content_type="application/pdf")
        book.save()

        res_stream = self.client.get(f"{self.books_url}{book_id}/view/")
        self.assertEqual(res_stream.status_code, status.HTTP_200_OK)
        self.assertEqual(res_stream["Content-Type"], "application/pdf")
        self.assertTrue(res_stream["Content-Disposition"].startswith("inline"))
        self.assertNotIn("attachment", res_stream["Content-Disposition"].lower())

        # 5. Strict Recertification Decontamination Check
        for key in ["last_certified", "recertification_interval_months", "recertification_status"]:
            self.assertNotIn(key, res_sms.data)

    def test_scenario_2_part66_basic_licencing_syllabus_exploration(self):
        """TC-T4-SC02: EASA Part-66 Basic Licencing Student Syllabus Exploration (M01-M18)."""
        call_command("seed_curriculum", stdout=io.StringIO())
        self.client.force_authenticate(user=self.student_user)

        # 1. Modular Syllabus Retrieval
        res_modules = self.client.get(f"{self.subjects_url}?category=module&ordering=code")
        self.assertEqual(res_modules.status_code, status.HTTP_200_OK)
        modules = res_modules.data if isinstance(res_modules.data, list) else res_modules.data.get("results", [])
        self.assertEqual(len(modules), 18)

        codes = [m["code"] for m in modules]
        expected_codes = [f"PART66-M{i:02d}" for i in range(1, 19)]
        self.assertEqual(codes, expected_codes)

        # 2. Targeted Technical Module Search
        res_avionic = self.client.get(f"{self.subjects_url}?search=Avionic")
        av_results = res_avionic.data if isinstance(res_avionic.data, list) else res_avionic.data.get("results", [])
        self.assertTrue(any(m["code"] == "PART66-M13" for m in av_results))

        res_prop = self.client.get(f"{self.subjects_url}?search=Propeller")
        prop_results = res_prop.data if isinstance(res_prop.data, list) else res_prop.data.get("results", [])
        self.assertTrue(any(m["code"] == "PART66-M17" for m in prop_results))

        # 3. Revision Study Time Aggregation
        res_notes = self.client.get(self.notes_url)
        all_notes = res_notes.data if isinstance(res_notes.data, list) else res_notes.data.get("results", [])
        module_subjects_ids = {m["id"] for m in modules}
        module_notes = [n for n in all_notes if str(n["subject"]) in module_subjects_ids or n["subject"] in module_subjects_ids]
        self.assertEqual(len(module_notes), 18)

        total_read_minutes = sum(int(re.search(r"\d+", n["read_time"]).group()) for n in module_notes)
        self.assertEqual(total_read_minutes, 282)  # Exactly 282 minutes across 18 notes

        # 4. View-Only Textbook Presence
        res_books = self.client.get(self.books_url)
        all_books = res_books.data if isinstance(res_books.data, list) else res_books.data.get("results", [])
        module_books = [b for b in all_books if str(b["subject"]) in module_subjects_ids or b["subject"] in module_subjects_ids]
        self.assertEqual(len(module_books), 18)
        for b in module_books:
            self.assertIn("view_url", b)
            self.assertNotIn("download_url", b)

    def test_scenario_3_training_organization_admin_full_lifecycle(self):
        """TC-T4-SC03: Training Director Full Curriculum Lifecycle (Add, Attach, Mutate, Decommission)."""
        call_command("seed_curriculum", stdout=io.StringIO())
        self.client.force_authenticate(user=self.admin_user)

        # Baseline
        self.assertEqual(Subject.objects.count(), 24)
        self.assertEqual(Book.objects.count(), 25)
        self.assertEqual(Note.objects.count(), 25)

        # 1. Admin creates custom course A320-TYPE-FAM
        course_payload = {
            "code": "A320-TYPE-FAM",
            "title": "Airbus A320 Technical Familiarisation Course",
            "category": "course",
            "subcategory": "EASA PART-145 & PART-M",
            "description": "Comprehensive line maintenance familiarisation for Airbus A320ceo/neo with CFM56 and LEAP-1A powerplants.",
            "price": "499.00",
            "duration": "40 Hours",
            "status": "Active",
            "icon": "Plane",
        }
        res_create = self.client.post(self.subjects_url, course_payload, format="json")
        self.assertEqual(res_create.status_code, status.HTTP_201_CREATED)
        subject_id = res_create.data["id"]
        self.assertEqual(Subject.objects.count(), 25)

        # 2. Attach technical manual
        book_payload = {
            "subject": subject_id,
            "title": "Airbus A320 Maintenance Training Manual",
            "format": "PDF (upload)",
            "file_name": "A320_Manual.pdf",
            "file_size": "45.0 MB",
            "pages": 520,
        }
        res_book = self.client.post(self.books_url, book_payload, format="json")
        self.assertEqual(res_book.status_code, status.HTTP_201_CREATED)
        book_id = res_book.data["id"]

        # 3. Attach study notes
        res_note1 = self.client.post(
            self.notes_url,
            {
                "subject": subject_id,
                "title": "Fly-By-Wire Architecture & Flight Control Laws",
                "read_time": "20 min",
                "content": "Flight control laws detail.",
                "order": 0,
            },
            format="json",
        )
        self.assertEqual(res_note1.status_code, status.HTTP_201_CREATED)
        note1_id = res_note1.data["id"]

        res_note2 = self.client.post(
            self.notes_url,
            {
                "subject": subject_id,
                "title": "CFM56 vs LEAP-1A Powerplant Maintenance Differences",
                "read_time": "15 min",
                "content": "Engine differences detail.",
                "order": 1,
            },
            format="json",
        )
        self.assertEqual(res_note2.status_code, status.HTTP_201_CREATED)
        note2_id = res_note2.data["id"]

        self.assertEqual(Book.objects.count(), 26)
        self.assertEqual(Note.objects.count(), 27)

        # 4. Student Catalog Discovery
        self.client.force_authenticate(user=self.student_user)
        res_student_cat = self.client.get(f"{self.subjects_url}?category=course")
        student_courses = res_student_cat.data if isinstance(res_student_cat.data, list) else res_student_cat.data.get("results", [])
        self.assertTrue(any(c["code"] == "A320-TYPE-FAM" for c in student_courses))

        # 5. Admin mutations (Discount price & Reorder notes)
        self.client.force_authenticate(user=self.admin_user)
        res_patch_subj = self.client.patch(f"{self.subjects_url}{subject_id}/", {"price": "449.00"}, format="json")
        self.assertEqual(res_patch_subj.status_code, status.HTTP_200_OK)
        res_patch_n1 = self.client.patch(f"{self.notes_url}{note1_id}/", {"order": 1}, format="json")
        self.assertEqual(res_patch_n1.status_code, status.HTTP_200_OK)
        res_patch_n2 = self.client.patch(f"{self.notes_url}{note2_id}/", {"order": 0}, format="json")
        self.assertEqual(res_patch_n2.status_code, status.HTTP_200_OK)

        # Student verifies mutations
        self.client.force_authenticate(user=self.student_user)
        res_detail = self.client.get(f"{self.subjects_url}{subject_id}/")
        self.assertEqual(res_detail.data["price"], "449.00")
        notes = res_detail.data["notes"]
        self.assertEqual(notes[0]["title"], "CFM56 vs LEAP-1A Powerplant Maintenance Differences")
        self.assertEqual(notes[1]["title"], "Fly-By-Wire Architecture & Flight Control Laws")

        # 6. Decommissioning & Cascade Deletion
        self.client.force_authenticate(user=self.admin_user)
        res_del = self.client.delete(f"{self.subjects_url}{subject_id}/")
        self.assertEqual(res_del.status_code, status.HTTP_204_NO_CONTENT)

        self.assertEqual(Subject.objects.count(), 24)
        self.assertEqual(Book.objects.count(), 25)
        self.assertEqual(Note.objects.count(), 25)
        self.assertFalse(Book.objects.filter(id=book_id).exists())
        self.assertFalse(Note.objects.filter(id=note1_id).exists())

    def test_scenario_4_regulatory_compliance_audit_book_view_only(self):
        """TC-T4-SC04: Regulatory Compliance Audit on Book Access (View-Only, Zero Downloads)."""
        call_command("seed_curriculum", stdout=io.StringIO())
        self.client.force_authenticate(user=self.student_user)

        # 1. Full Textbook Inventory Audit
        res_books = self.client.get(self.books_url)
        self.assertEqual(res_books.status_code, status.HTTP_200_OK)
        books = res_books.data if isinstance(res_books.data, list) else res_books.data.get("results", [])
        self.assertEqual(len(books), 25)

        # 2. Strict Serializer Schema Audit
        allowed_keys = {"id", "subject", "title", "format", "file", "file_name", "file_size", "pages", "view_url", "created_at", "updated_at"}
        prohibited_keys = {"download_url", "download_link", "direct_download", "download", "file_download"}

        for b in books:
            self.assertTrue(set(b.keys()).issubset(allowed_keys))
            for p_key in prohibited_keys:
                self.assertNotIn(p_key, b)
            self.assertEqual(b["format"], "PDF (upload)")
            self.assertGreater(b["pages"], 0)
            self.assertTrue(b["file_size"].endswith("MB"))

        # 3. Inline Header Audit
        test_book = Book.objects.first()
        test_book.file = SimpleUploadedFile("audit.pdf", b"%PDF-1.4 audit manual", content_type="application/pdf")
        test_book.save()

        res_stream = self.client.get(f"{self.books_url}{test_book.id}/view/")
        self.assertEqual(res_stream.status_code, status.HTTP_200_OK)
        self.assertEqual(res_stream["Content-Type"], "application/pdf")
        disposition = res_stream.get("Content-Disposition", "")
        self.assertTrue(disposition.startswith("inline"))
        self.assertNotIn("attachment", disposition.lower())

        # 4. Penetration Probing on Download Endpoints
        self.assertEqual(self.client.get(f"{self.books_url}{test_book.id}/download/").status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.client.post(f"{self.books_url}{test_book.id}/download/").status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.client.get(f"{self.subjects_url}{test_book.subject.id}/books/{test_book.id}/download/").status_code, status.HTTP_404_NOT_FOUND)

        # 5. Access Boundaries
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get(f"{self.books_url}{test_book.id}/view/").status_code, status.HTTP_401_UNAUTHORIZED)

        self.client.force_authenticate(user=self.student_user)
        self.assertEqual(self.client.delete(f"{self.books_url}{test_book.id}/").status_code, status.HTTP_403_FORBIDDEN)

    def test_scenario_5_system_cold_start_and_idempotent_seeding_pipeline(self):
        """TC-T4-SC05: Cold-Start Deployment & Idempotent Seeding Pipeline."""
        # 1. Clean Slate State
        self.assertEqual(Subject.objects.count(), 0)
        self.assertEqual(Book.objects.count(), 0)
        self.assertEqual(Note.objects.count(), 0)

        # API health check
        res_root = self.client.get(self.root_url)
        self.assertEqual(res_root.status_code, status.HTTP_200_OK)

        # 2. Pipeline Initial Seeding Run
        out = io.StringIO()
        call_command("seed_curriculum", stdout=out)

        self.assertEqual(Subject.objects.filter(category="course").count(), 6)
        self.assertEqual(Subject.objects.filter(category="module").count(), 18)
        self.assertEqual(Subject.objects.count(), 24)
        self.assertEqual(Book.objects.count(), 25)
        self.assertEqual(Note.objects.count(), 25)

        # 3. Recertification Excision Audit
        for s in Subject.objects.all():
            self.assertFalse(hasattr(s, "last_certified"))
            self.assertFalse(hasattr(s, "recertification_interval_months"))
            self.assertFalse(hasattr(s, "recertification_status"))
            self.assertNotIn("last_certified", s.__dict__)
            self.assertNotIn("recertification_interval_months", s.__dict__)

        # 4. Pipeline Idempotent Second Run
        call_command("seed_curriculum", stdout=out)
        self.assertEqual(Subject.objects.count(), 24)
        self.assertEqual(Book.objects.count(), 25)
        self.assertEqual(Note.objects.count(), 25)

        # 5. Immediate Availability to Consumers
        self.client.force_authenticate(user=self.student_user)
        res_courses = self.client.get(f"{self.subjects_url}?category=course")
        res_modules = self.client.get(f"{self.subjects_url}?category=module")
        courses = res_courses.data if isinstance(res_courses.data, list) else res_courses.data.get("results", [])
        modules = res_modules.data if isinstance(res_modules.data, list) else res_modules.data.get("results", [])

        self.assertEqual(len(courses), 6)
        self.assertEqual(len(modules), 18)
