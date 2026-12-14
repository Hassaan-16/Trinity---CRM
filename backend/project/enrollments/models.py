import secrets
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from project.core.models import BaseModel


def generate_order_number() -> str:
    """Generate a unique human-readable order number (e.g. ORD-2026-482910)."""
    year = timezone.now().year
    token = secrets.token_hex(3).upper()
    return f"ORD-{year}-{token}"


class OrderStatus(models.TextChoices):
    PENDING_APPROVAL = "PENDING_APPROVAL", "Pending Approval"
    COMPLETED = "COMPLETED", "Completed"
    REJECTED = "REJECTED", "Rejected"


class EntitlementAction(models.TextChoices):
    GRANTED = "GRANTED", "Access Granted"
    REVOKED = "REVOKED", "Access Revoked"
    ORDER_REJECTED = "ORDER_REJECTED", "Wire Order Rejected"


class Order(BaseModel):
    """
    External bank wire tuition order denominated strictly in Euro (EUR €).
    Requires manual registrar verification before transitioning from PENDING_APPROVAL to COMPLETED.
    """

    order_number = models.CharField(
        max_length=32,
        unique=True,
        db_index=True,
        default=generate_order_number,
    )
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="orders",
    )
    subjects = models.ManyToManyField(
        "curriculum.Subject",
        related_name="orders",
    )
    total_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    currency = models.CharField(max_length=10, default="EUR")
    status = models.CharField(
        max_length=24,
        choices=OrderStatus.choices,
        default=OrderStatus.PENDING_APPROVAL,
        db_index=True,
    )
    payment_reference = models.CharField(max_length=120, db_index=True)
    remitting_bank = models.CharField(max_length=150, blank=True, default="")
    proof_notes = models.TextField(blank=True, default="")
    proof_file = models.FileField(upload_to="wire_proofs/%Y/%m/", null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_orders",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Order"
        verbose_name_plural = "Orders"

    def clean(self):
        errors = {}
        if self.total_amount is not None and self.total_amount < Decimal("0.00"):
            errors["total_amount"] = "Total amount in EUR cannot be negative."
        if self.currency != "EUR":
            errors["currency"] = "All academy orders must use the EUR currency standard."
        if not self.payment_reference or not str(self.payment_reference).strip():
            errors["payment_reference"] = "Bank wire payment reference is required."
        if self.status not in OrderStatus.values:
            errors["status"] = f"Invalid order status '{self.status}'."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.order_number} - {self.student.email} (€{self.total_amount} [{self.status}])"


class CourseEntitlement(BaseModel):
    """
    Represents a student's enrollment access right to a specific curriculum Subject.
    Strictly excludes recertification fields per platform scope directives.
    """

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="course_entitlements",
    )
    subject = models.ForeignKey(
        "curriculum.Subject",
        on_delete=models.CASCADE,
        related_name="entitlements",
    )
    is_active = models.BooleanField(default=True, db_index=True)
    source_order = models.ForeignKey(
        Order,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="granted_entitlements",
    )
    granted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="granted_entitlements",
    )
    granted_at = models.DateTimeField(default=timezone.now)
    revoked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="revoked_entitlements",
    )
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-granted_at", "-created_at"]
        verbose_name = "Course Entitlement"
        verbose_name_plural = "Course Entitlements"
        constraints = [
            models.UniqueConstraint(
                fields=["student", "subject"],
                name="unique_student_subject_entitlement",
            )
        ]

    def __str__(self):
        state = "Active" if self.is_active else "Revoked"
        return f"{self.student.email} -> {self.subject.code} ({state})"


class EntitlementAuditLog(BaseModel):
    """
    Immutable financial & entitlement audit ledger fulfilling REQ-OBS-002.
    Logs every registrar grant, revocation, or wire rejection with snapshot emails and wire references.
    """

    action = models.CharField(
        max_length=24,
        choices=EntitlementAction.choices,
        db_index=True,
    )
    admin = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="entitlement_audit_actions",
    )
    admin_email = models.EmailField()
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="entitlement_audit_entries",
    )
    student_email = models.EmailField()
    subject = models.ForeignKey(
        "curriculum.Subject",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="entitlement_audit_entries",
    )
    subject_code = models.CharField(max_length=50, blank=True, default="")
    order = models.ForeignKey(
        Order,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_logs",
    )
    payment_reference = models.CharField(max_length=120, blank=True, default="")
    notes = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Entitlement Audit Log"
        verbose_name_plural = "Entitlement Audit Logs"

    def __str__(self):
        return f"[{self.action}] {self.student_email} ({self.subject_code or 'ORDER'}) by {self.admin_email}"
