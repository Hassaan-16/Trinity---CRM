import uuid
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from project.enrollments.api.v1.serializers import (
    CourseEntitlementSerializer,
    EntitlementAuditLogSerializer,
    OrderSerializer,
)
from project.enrollments.models import (
    CourseEntitlement,
    EntitlementAction,
    EntitlementAuditLog,
    Order,
    OrderStatus,
)
from project.enrollments.services import EnrollmentDomainError, EnrollmentService
from project.enrollments.tests.base import BaseEnrollmentsTestCase


class EnrollmentModelsAndServicesTestCase(BaseEnrollmentsTestCase):
    """Tier 1: Domain models, EUR constraints, recertification exclusion, and atomic reconciliation services."""

    def test_models_use_uuid_pks_str_representations_and_unique_entitlement_constraint(self):
        order = EnrollmentService.submit_wire_order(
            student=self.student_one,
            subjects=[self.course_sms],
            payment_reference="TRIN-ALE-8821",
            remitting_bank="Barclays",
        )
        self.assertIsInstance(order.id, uuid.UUID)
        self.assertEqual(order.currency, "EUR")
        self.assertEqual(order.total_amount, Decimal("349.00"))
        self.assertEqual(order.status, OrderStatus.PENDING_APPROVAL)
        self.assertIn("€349.00", str(order))

        EnrollmentService.grant_access_batch(
            admin=self.admin_user,
            subject=self.course_sms,
            students=[self.student_one],
        )
        ent = CourseEntitlement.objects.get(student=self.student_one, subject=self.course_sms)
        audit = EntitlementAuditLog.objects.first()

        self.assertIsInstance(ent.id, uuid.UUID)
        self.assertIsInstance(audit.id, uuid.UUID)
        self.assertIn("Active", str(ent))
        self.assertIn("GRANTED", str(audit))

        # UniqueConstraint on (student, subject) prevents duplicate entitlement rows
        with self.assertRaises(IntegrityError), transaction.atomic():
            CourseEntitlement.objects.create(
                student=self.student_one,
                subject=self.course_sms,
                is_active=True,
            )

    def test_order_model_clean_enforces_eur_currency_non_negative_amount_and_reference(self):
        bad_currency = Order(
            student=self.student_one,
            total_amount=Decimal("100.00"),
            currency="USD",
            payment_reference="REF-1",
        )
        with self.assertRaises(ValidationError):
            bad_currency.full_clean()

        bad_amount = Order(
            student=self.student_one,
            total_amount=Decimal("-10.00"),
            currency="EUR",
            payment_reference="REF-1",
        )
        with self.assertRaises(ValidationError):
            bad_amount.full_clean()

        bad_ref = Order(
            student=self.student_one,
            total_amount=Decimal("100.00"),
            currency="EUR",
            payment_reference="   ",
        )
        with self.assertRaises(ValidationError):
            bad_ref.full_clean()

    def test_strict_exclusion_of_recertification_fields_across_models_and_serializers(self):
        """Verify zero recertification fields or properties exist in Phase 4 models and serializers."""
        forbidden_substrings = ("recert", "last_certified", "certified_date")

        for model_cls in (Order, CourseEntitlement, EntitlementAuditLog):
            field_names = [f.name for f in model_cls._meta.get_fields()]
            for fname in field_names:
                for term in forbidden_substrings:
                    self.assertNotIn(term, fname.lower())

        for ser_cls in (OrderSerializer, CourseEntitlementSerializer, EntitlementAuditLogSerializer):
            for fname in ser_cls.Meta.fields:
                for term in forbidden_substrings:
                    self.assertNotIn(term, fname.lower())

    def test_multi_subject_bundle_order_reconciles_only_when_all_subjects_are_granted(self):
        # Student 1 places a bundle wire order for FTS (€249) + Module 1 (€199) = €448.00
        bundle_order = EnrollmentService.submit_wire_order(
            student=self.student_one,
            subjects=[self.course_fts, self.module_m01],
            payment_reference="TRIN-ALE-4480",
        )
        self.assertEqual(bundle_order.total_amount, Decimal("448.00"))

        # Admin grants ONLY FTS first -> FTS unlocked, but bundle order stays PENDING_APPROVAL until M01 is granted
        res_part1 = EnrollmentService.grant_access_batch(
            admin=self.admin_user,
            subject=self.course_fts,
            students=[self.student_one],
        )
        bundle_order.refresh_from_db()
        self.assertEqual(res_part1["reconciled_orders_count"], 0)
        self.assertEqual(bundle_order.status, OrderStatus.PENDING_APPROVAL)
        self.assertTrue(
            EnrollmentService.user_has_active_entitlement(self.student_one, self.course_fts)
        )
        self.assertFalse(
            EnrollmentService.user_has_active_entitlement(self.student_one, self.module_m01)
        )

        # Admin now grants M01 -> all bundle subjects are active -> bundle order transitions to COMPLETED
        res_part2 = EnrollmentService.grant_access_batch(
            admin=self.admin_user,
            subject=self.module_m01,
            students=[self.student_one],
        )
        bundle_order.refresh_from_db()
        self.assertEqual(res_part2["reconciled_orders_count"], 1)
        self.assertEqual(bundle_order.status, OrderStatus.COMPLETED)
        self.assertEqual(bundle_order.reviewed_by, self.admin_user)
        self.assertIsNotNone(bundle_order.reviewed_at)

    def test_approve_order_and_reject_order_state_machine_and_resubmission(self):
        # 1. Direct approve_order unlocks all subjects in a bundle at once
        order_a = EnrollmentService.submit_wire_order(
            student=self.student_one,
            subjects=[self.course_fts, self.module_m01],
            payment_reference="WIRE-BUNDLE-01",
        )
        approved = EnrollmentService.approve_order(self.admin_user, order_a.id)
        self.assertEqual(approved.status, OrderStatus.COMPLETED)
        self.assertEqual(
            CourseEntitlement.objects.filter(student=self.student_one, is_active=True).count(),
            2,
        )
        # Cannot re-approve or reject an already COMPLETED order
        with self.assertRaises(EnrollmentDomainError):
            EnrollmentService.approve_order(self.admin_user, order_a.id)
        with self.assertRaises(EnrollmentDomainError):
            EnrollmentService.reject_order(self.admin_user, order_a.id, "Too late")

        # 2. reject_order marks PENDING_APPROVAL as REJECTED, logs ORDER_REJECTED, and unblocks resubmission
        order_b = EnrollmentService.submit_wire_order(
            student=self.student_two,
            subjects=[self.course_sms],
            payment_reference="BAD-WIRE-000",
        )
        rejected = EnrollmentService.reject_order(
            self.admin_user,
            order_b.id,
            rejection_reason="Wire narration did not match bank statement.",
        )
        self.assertEqual(rejected.status, OrderStatus.REJECTED)
        self.assertEqual(rejected.rejection_reason, "Wire narration did not match bank statement.")
        self.assertTrue(
            EntitlementAuditLog.objects.filter(
                action=EntitlementAction.ORDER_REJECTED,
                order=order_b,
                payment_reference="BAD-WIRE-000",
            ).exists()
        )

        # Student 2 can now submit a corrected wire order for the same course
        order_b_retry = EnrollmentService.submit_wire_order(
            student=self.student_two,
            subjects=[self.course_sms],
            payment_reference="VALID-WIRE-999",
        )
        self.assertEqual(order_b_retry.status, OrderStatus.PENDING_APPROVAL)

    def test_revoke_and_regrant_lifecycle_preserves_single_entitlement_and_full_audit_trail(self):
        EnrollmentService.grant_access_batch(
            admin=self.admin_user,
            subject=self.course_sms,
            students=[self.student_one],
        )
        EnrollmentService.revoke_access_batch(
            admin=self.admin_user,
            subject=self.course_sms,
            students=[self.student_one],
            notes="Temporary compliance hold",
        )
        ent = CourseEntitlement.objects.get(student=self.student_one, subject=self.course_sms)
        self.assertFalse(ent.is_active)
        self.assertEqual(ent.revoked_by, self.admin_user)
        self.assertIsNotNone(ent.revoked_at)

        # Re-granting reactivates the existing row cleanly
        EnrollmentService.grant_access_batch(
            admin=self.admin_user,
            subject=self.course_sms,
            students=[self.student_one],
            notes="Hold cleared",
        )
        ent.refresh_from_db()
        self.assertTrue(ent.is_active)
        self.assertIsNone(ent.revoked_by)
        self.assertIsNone(ent.revoked_at)
        self.assertEqual(
            CourseEntitlement.objects.filter(student=self.student_one, subject=self.course_sms).count(),
            1,
        )

        logs = list(
            EntitlementAuditLog.objects.filter(
                student=self.student_one, subject=self.course_sms
            ).order_by("created_at")
        )
        self.assertEqual(
            [log.action for log in logs],
            [EntitlementAction.GRANTED, EntitlementAction.REVOKED, EntitlementAction.GRANTED],
        )
