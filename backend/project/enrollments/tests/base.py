import os
import shutil
import tempfile
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from project.curriculum.models import Subject, SubjectCategory, SubjectStatus
from project.users.models import UserRole

User = get_user_model()


class BaseEnrollmentsTestCase(TestCase):
    """Shared base fixture providing isolated media root, dual-role accounts, and curriculum subjects."""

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

        self.admin_user = User.objects.create_superuser(
            email="registrar.chief@trinityaviation.com",
            password="AdminPassword123!",
            full_name="Chief Registrar",
            role=UserRole.ADMIN,
        )

        self.staff_admin = User.objects.create_user(
            email="registrar.staff@trinityaviation.com",
            password="AdminPassword123!",
            full_name="Deputy Registrar",
            role=UserRole.ADMIN,
            is_staff=True,
            is_superuser=False,
        )

        self.student_one = User.objects.create_user(
            email="alex.vance@trinityaviation.com",
            password="StudentPassword123!",
            full_name="Alex Vance",
            place_of_birth_country="United Kingdom",
            phone="+44 7700 900077",
            role=UserRole.STUDENT,
        )

        self.student_two = User.objects.create_user(
            email="lukas.meyer@trinityaviation.com",
            password="StudentPassword123!",
            full_name="Lukas Meyer",
            place_of_birth_country="Germany",
            phone="+49 151 23456789",
            role=UserRole.STUDENT,
        )

        self.inactive_student = User.objects.create_user(
            email="suspended.cadet@trinityaviation.com",
            password="StudentPassword123!",
            full_name="Suspended Cadet",
            role=UserRole.STUDENT,
            is_active=False,
        )

        self.course_sms = self.create_subject(
            code="EASA-SMS-HF",
            title="Safety Management System + Human Factor (SMS + HF) Initial Course",
            category=SubjectCategory.COURSE,
            price=Decimal("349.00"),
        )
        self.course_fts = self.create_subject(
            code="EASA-FTS-PH2",
            title="Fuel Tank Safety (FTS) Initial Course",
            category=SubjectCategory.COURSE,
            price=Decimal("249.00"),
        )
        self.module_m01 = self.create_subject(
            code="PART66-M01",
            title="Module 1: Mathematics",
            category=SubjectCategory.MODULE,
            price=Decimal("199.00"),
        )

        self.root_url = "/api/v1/enrollments/"
        self.bank_details_url = "/api/v1/enrollments/bank-details/"
        self.orders_url = "/api/v1/enrollments/orders/"
        self.submit_wire_url = "/api/v1/enrollments/orders/submit-wire/"
        self.my_orders_url = "/api/v1/enrollments/orders/my-orders/"
        self.orders_summary_url = "/api/v1/enrollments/orders/summary/"
        self.entitlements_url = "/api/v1/enrollments/entitlements/"
        self.my_entitlements_url = "/api/v1/enrollments/my-entitlements/"
        self.check_access_url = "/api/v1/enrollments/check-access/"
        self.access_matrix_url = "/api/v1/enrollments/access-matrix/"
        self.grant_access_url = "/api/v1/enrollments/grant-access/"
        self.revoke_access_url = "/api/v1/enrollments/revoke-access/"
        self.provision_student_url = "/api/v1/enrollments/provision-student/"
        self.audit_logs_url = "/api/v1/enrollments/audit-logs/"

    def create_subject(
        self,
        code="PART66-M02",
        title="Module 2: Physics",
        category=SubjectCategory.MODULE,
        price=Decimal("199.00"),
        status_val=SubjectStatus.ACTIVE,
    ) -> Subject:
        return Subject.objects.create(
            code=code,
            title=title,
            category=category,
            subcategory="EASA PART-145" if category == SubjectCategory.COURSE else "EASA PART-66",
            description=f"Official EASA syllabus for {code}.",
            price=price,
            duration="28 Hours",
            status=status_val,
            icon="ShieldCheck",
        )
