from decimal import Decimal
from unittest import mock

from django.contrib import admin
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.test import override_settings
from rest_framework import status

from project.curriculum.models import SubjectStatus
from project.enrollments.models import (
    CourseEntitlement,
    EntitlementAuditLog,
    Order,
    OrderStatus,
)
from project.enrollments.tasks import (
    dispatch_task_on_commit,
    send_enrollment_granted_email_task,
)
from project.enrollments.tests.base import BaseEnrollmentsTestCase


class EnrollmentBoundariesCeleryAndAdminTestCase(BaseEnrollmentsTestCase):
    """Tier 2 & Tier 5: Price-tampering & duplicate blocks, file validation, Celery email tasks, and Django Admin."""

    def test_price_tampering_status_spoofing_and_duplicate_wire_submissions_blocked(self):
        self.client.force_authenticate(user=self.student_one)

        # Attacker attempts to spoof total_amount=0.01, currency=USD, and status=COMPLETED
        res = self.client.post(
            self.submit_wire_url,
            {
                "subject": str(self.course_sms.id),
                "payment_reference": "TRIN-ALE-5001",
                "total_amount": "0.01",
                "currency": "USD",
                "status": "COMPLETED",
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        data = res.json()
        # Server enforces authoritative EUR price (€349.00) and PENDING_APPROVAL status
        self.assertEqual(data["total_amount"], "349.00")
        self.assertEqual(data["currency"], "EUR")
        self.assertEqual(data["status"], OrderStatus.PENDING_APPROVAL)

        # Submitting a second pending order for the same subject is rejected with 400
        dup_pending = self.client.post(
            self.submit_wire_url,
            {
                "subject": str(self.course_sms.id),
                "payment_reference": "TRIN-ALE-5002",
            },
            format="json",
        )
        self.assertEqual(dup_pending.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("pending", dup_pending.json()["detail"].lower())

        # Once approved, submitting a new order for an already-enrolled subject is ALSO rejected with 400
        self.client.force_authenticate(user=self.admin_user)
        self.client.post(f"{self.orders_url}{data['id']}/approve/", {}, format="json")

        self.client.force_authenticate(user=self.student_one)
        dup_active = self.client.post(
            self.submit_wire_url,
            {
                "subject": str(self.course_sms.id),
                "payment_reference": "TRIN-ALE-5003",
            },
            format="json",
        )
        self.assertEqual(dup_active.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("active enrollment", dup_active.json()["detail"].lower())

        # Draft or Archived subjects cannot be purchased
        draft_subj = self.create_subject(
            code="DRAFT-COURSE-99",
            status_val=SubjectStatus.DRAFT,
            price=Decimal("150.00"),
        )
        draft_res = self.client.post(
            self.submit_wire_url,
            {"subject": str(draft_subj.id), "payment_reference": "TRIN-DRAFT-1"},
            format="json",
        )
        self.assertEqual(draft_res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_wire_proof_file_upload_accepts_pdf_and_rejects_executables(self):
        self.client.force_authenticate(user=self.student_one)

        valid_pdf = SimpleUploadedFile(
            "wire_receipt.pdf",
            b"%PDF-1.4 bank wire receipt slip\n",
            content_type="application/pdf",
        )
        ok_res = self.client.post(
            self.submit_wire_url,
            {
                "subject": str(self.course_fts.id),
                "payment_reference": "TRIN-SLIP-01",
                "proof_file": valid_pdf,
            },
            format="multipart",
        )
        self.assertEqual(ok_res.status_code, status.HTTP_201_CREATED)
        self.assertTrue(ok_res.json()["proof_file_name"].endswith(".pdf"))

        bad_exe = SimpleUploadedFile(
            "payload.exe",
            b"MZ\x90\x00",
            content_type="application/octet-stream",
        )
        bad_res = self.client.post(
            self.submit_wire_url,
            {
                "subject": str(self.module_m01.id),
                "payment_reference": "TRIN-SLIP-BAD",
                "proof_file": bad_exe,
            },
            format="multipart",
        )
        self.assertEqual(bad_res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_atomic_batch_rollback_on_invalid_targets_and_defensive_filter_safety(self):
        self.client.force_authenticate(user=self.admin_user)

        # Granting to an ADMIN account in a batch with a valid student rejects & rolls back ENTIRE batch
        bad_batch = self.client.post(
            self.grant_access_url,
            {
                "subject": str(self.course_sms.id),
                "student_emails": [self.student_one.email, self.admin_user.email],
            },
            format="json",
        )
        self.assertEqual(bad_batch.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(CourseEntitlement.objects.count(), 0)
        self.assertEqual(EntitlementAuditLog.objects.count(), 0)

        # Revoking when student 2 does not have access rolls back student 1's revocation in the same batch!
        self.client.post(
            self.grant_access_url,
            {"subject": str(self.course_sms.id), "student": self.student_one.email},
            format="json",
        )
        bad_revoke = self.client.post(
            self.revoke_access_url,
            {
                "subject": str(self.course_sms.id),
                "student_emails": [self.student_one.email, self.student_two.email],
            },
            format="json",
        )
        self.assertEqual(bad_revoke.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertTrue(
            CourseEntitlement.objects.get(student=self.student_one, subject=self.course_sms).is_active
        )

        # Malformed UUIDs and SQLi filter strings return 200 empty or 404 (never 500)
        safe_empty_queries = [
            f"{self.orders_url}?status=UNKNOWN",
            f"{self.orders_url}?student=not-a-uuid",
            f"{self.orders_url}?subject=' OR 1=1--",
            f"{self.entitlements_url}?student=not-a-uuid",
            f"{self.entitlements_url}?is_active=maybe",
            f"{self.audit_logs_url}?action=BOGUS",
            f"{self.audit_logs_url}?order=not-a-uuid",
        ]
        for q_url in safe_empty_queries:
            res = self.client.get(q_url)
            self.assertEqual(res.status_code, status.HTTP_200_OK, f"Expected 200 on {q_url}")
            self.assertEqual(res.json()["count"], 0)

        for four_oh_four_url in (
            f"{self.orders_url}not-a-uuid/",
            f"{self.entitlements_url}not-a-uuid/",
            f"{self.audit_logs_url}not-a-uuid/",
            f"{self.access_matrix_url}?subject=not-a-uuid",
            f"{self.check_access_url}?subject=not-a-uuid",
        ):
            self.assertEqual(
                self.client.get(four_oh_four_url).status_code,
                status.HTTP_404_NOT_FOUND,
                f"Expected 404 on {four_oh_four_url}",
            )

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        CELERY_TASK_ALWAYS_EAGER=True,
    )
    def test_celery_email_notifications_for_wire_submit_grant_and_reject(self):
        mail.outbox.clear()

        # 1. Wire submission dispatches EUR receipt email on commit
        self.client.force_authenticate(user=self.student_one)
        with self.captureOnCommitCallbacks(execute=True):
            wire_res = self.client.post(
                self.submit_wire_url,
                {
                    "subject": str(self.course_sms.id),
                    "payment_reference": "TRIN-MAIL-101",
                },
                format="json",
            )
        self.assertEqual(wire_res.status_code, status.HTTP_201_CREATED)
        order_id = wire_res.json()["id"]
        order_num = wire_res.json()["order_number"]
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(order_num, mail.outbox[0].subject)
        self.assertIn("€349.00 EUR", mail.outbox[0].body)
        self.assertIn("TRIN-MAIL-101", mail.outbox[0].body)

        # 2. Granting access dispatches enrollment activation email on commit
        mail.outbox.clear()
        self.client.force_authenticate(user=self.admin_user)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(
                self.grant_access_url,
                {
                    "subject": str(self.course_sms.id),
                    "student_ids": [str(self.student_one.id)],
                },
                format="json",
            )
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Activated", mail.outbox[0].subject)
        self.assertIn(self.course_sms.title, mail.outbox[0].body)

        # 3. Rejecting a wire order dispatches rejection notice email on commit
        mail.outbox.clear()
        self.client.force_authenticate(user=self.student_two)
        with self.captureOnCommitCallbacks(execute=True):
            w2 = self.client.post(
                self.submit_wire_url,
                {"subject": str(self.course_fts.id), "payment_reference": "TRIN-REJECT-2"},
                format="json",
            )
        mail.outbox.clear()
        self.client.force_authenticate(user=self.admin_user)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(
                f"{self.orders_url}{w2.json()['id']}/reject/",
                {"rejection_reason": "Insufficient wire settlement"},
                format="json",
            )
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Insufficient wire settlement", mail.outbox[0].body)

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        CELERY_TASK_ALWAYS_EAGER=False,
    )
    def test_celery_broker_outage_fallback_and_transaction_rollback_silence(self):
        mail.outbox.clear()

        # 1. If Redis broker raises ConnectionError on .delay(), fallback still delivers email without crashing API
        self.client.force_authenticate(user=self.admin_user)
        with mock.patch.object(
            send_enrollment_granted_email_task,
            "delay",
            side_effect=ConnectionError("Redis broker offline"),
        ):
            with self.captureOnCommitCallbacks(execute=True):
                res = self.client.post(
                    self.grant_access_url,
                    {
                        "subject": str(self.module_m01.id),
                        "student_ids": [str(self.student_one.id)],
                    },
                    format="json",
                )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(mail.outbox), 1)

        # 2. If an enclosing DB transaction rolls back, on_commit NEVER fires the email task
        mail.outbox.clear()
        with self.captureOnCommitCallbacks(execute=True):
            try:
                with transaction.atomic():
                    dispatch_task_on_commit(
                        send_enrollment_granted_email_task,
                        self.student_two.email,
                        self.student_two.full_name,
                        [self.course_fts.title],
                    )
                    raise RuntimeError("Simulated DB rollback")
            except RuntimeError:
                pass
        self.assertEqual(len(mail.outbox), 0)

    def test_django_admin_registrations_and_immutable_audit_log_permissions(self):
        for model in (Order, CourseEntitlement, EntitlementAuditLog):
            self.assertIn(model, admin.site._registry)

        audit_admin = admin.site._registry[EntitlementAuditLog]
        self.assertFalse(audit_admin.has_add_permission(None))
        self.assertFalse(audit_admin.has_change_permission(None))

        # REQ-OBS-002: Non-root staff admin cannot delete audit logs; root superuser can
        staff_req = type("Req", (), {"user": self.staff_admin})()
        root_req = type("Req", (), {"user": self.admin_user})()
        self.assertFalse(audit_admin.has_delete_permission(staff_req))
        self.assertTrue(audit_admin.has_delete_permission(root_req))

        self.client.force_login(self.admin_user)
        for path in (
            "/admin/enrollments/order/",
            "/admin/enrollments/courseentitlement/",
            "/admin/enrollments/entitlementauditlog/",
        ):
            res = self.client.get(path)
            self.assertEqual(res.status_code, 200, f"Admin view failed at {path}")
