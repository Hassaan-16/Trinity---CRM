import os
import shutil
import tempfile
import uuid
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from project.curriculum.models import (
    Book,
    Note,
    Subject,
    SubjectCategory,
    SubjectStatus,
)
from project.users.models import UserRole

User = get_user_model()


class BaseCurriculumTestCase(TestCase):
    """Base fixture class providing authenticated users, temporary media root, and test factories."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.temp_media = tempfile.mkdtemp()
        cls._media_override = override_settings(MEDIA_ROOT=cls.temp_media)
        cls._media_override.enable()

    @classmethod
    def tearDownClass(cls):
        cls._media_override.disable()
        if os.path.exists(cls.temp_media):
            shutil.rmtree(cls.temp_media, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        super().setUp()
        self.client = APIClient()

        # 1. Admin User (Role: ADMIN, is_staff=True, is_superuser=True)
        self.admin_user = User.objects.create_superuser(
            email="admin.chief@trinityaviation.com",
            password="AdminPassword123!",
            full_name="Chief Admin",
            role=UserRole.ADMIN,
        )

        # 2. Student User (Role: STUDENT, is_staff=False, is_superuser=False)
        self.student_user = User.objects.create_user(
            email="cadet.student@trinityaviation.com",
            password="StudentPassword123!",
            full_name="Student Pilot",
            role=UserRole.STUDENT,
        )

        # 3. Canonical Endpoints
        self.root_url = "/api/v1/curriculum/"
        self.subjects_url = "/api/v1/curriculum/subjects/"
        self.books_url = "/api/v1/curriculum/books/"
        self.notes_url = "/api/v1/curriculum/notes/"

    def create_sample_subject(self, code="PART66-M01", category=SubjectCategory.MODULE, **kwargs):
        defaults = {
            "title": f"Test Subject {code}",
            "category": category,
            "subcategory": "EASA PART 66 - MODULES" if category == SubjectCategory.MODULE else "EASA PART-145 & PART-M",
            "description": "Standard syllabus description for testing.",
            "price": Decimal("199.00"),
            "duration": "35 Hours",
            "status": SubjectStatus.ACTIVE,
            "icon": "Calculator",
        }
        defaults.update(kwargs)
        return Subject.objects.create(code=code, **defaults)

    def create_sample_book(self, subject, title="Test Handbook", **kwargs):
        pdf_content = b"%PDF-1.4\n1 0 obj\n<< /Title (Test) >>\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF"
        uploaded_file = SimpleUploadedFile("sample_manual.pdf", pdf_content, content_type="application/pdf")
        defaults = {
            "format": "PDF (upload)",
            "file": uploaded_file,
            "file_name": "sample_manual.pdf",
            "file_size": "14.5 MB",
            "pages": 190,
        }
        defaults.update(kwargs)
        return Book.objects.create(subject=subject, title=title, **defaults)

    def create_sample_note(self, subject, title="Test Note", order=0, **kwargs):
        defaults = {
            "read_time": "15 min",
            "content": "High-yield revision notes content for test validation.",
            "order": order,
        }
        defaults.update(kwargs)
        return Note.objects.create(subject=subject, title=title, **defaults)
