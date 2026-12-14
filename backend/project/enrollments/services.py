import secrets
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.utils import timezone

from project.curriculum.models import Subject, SubjectStatus
from project.enrollments.models import (
    CourseEntitlement,
    EntitlementAction,
    EntitlementAuditLog,
    Order,
    OrderStatus,
    generate_order_number,
)
from project.enrollments.tasks import (
    dispatch_task_on_commit,
    send_enrollment_granted_email_task,
    send_order_rejected_email_task,
    send_wire_submitted_email_task,
)
from project.users.models import UserRole

User = get_user_model()

OFFICIAL_BANK_DETAILS = {
    "bank_name": "Standard Chartered Bank / Emirates NBD",
    "account_title": "Trinity Aviation Academy FZE",
    "iban": "GB79 SCBL 0023 9910 4458 19",
    "swift_bic": "SCBLGB2L",
    "branch": "London Heathrow Aviation Gateway / Dubai Aviation City",
    "currency": "EUR (€)",
    "contact_support": "admissions@trinityaviation.com | +44 20 7946 0912",
    "note": (
        "Notice: Payment is made externally via direct bank transfer. "
        "The admin manually approves each student upon receipt of cleared funds."
    ),
}


def generate_suggested_wire_reference(user=None) -> str:
    """Generate a candidate-specific wire narration code (e.g. TRIN-STU-4821)."""
    prefix = "STU"
    full_name = getattr(user, "full_name", "") or ""
    alpha = "".join(ch for ch in full_name.upper() if ch.isalpha())
    if len(alpha) >= 3:
        prefix = alpha[:3]
    digits = 1000 + secrets.randbelow(9000)
    return f"TRIN-{prefix}-{digits}"


class EnrollmentDomainError(Exception):
    """Domain validation or state-machine error in the enrollments workflow."""


class EnrollmentPermissionError(Exception):
    """Authorization violation in the enrollments workflow."""


class EnrollmentService:
    """
    Domain service implementing:
    - EUR (€) external bank wire order submission with anti-duplicate & price-tampering protection
    - Atomic 3-column Grant Access batch entitlement activation & pending order reconciliation
    - Entitlement revocation & order approval/rejection state transitions
    - Manual registrar student account provisioning with optional immediate enrollment (REQ-FUNC-018)
    - Immutable financial entitlement audit logging (REQ-OBS-002)
    - Transactional Celery email notifications (on_commit)
    """

    @staticmethod
    def user_has_active_entitlement(user, subject: Subject) -> bool:
        if not user or not getattr(user, "is_authenticated", False):
            return False
        if not getattr(user, "is_active", True):
            return False
        if (
            getattr(user, "role", None) == UserRole.ADMIN
            or getattr(user, "is_superuser", False)
            or getattr(user, "is_staff", False)
        ):
            return True
        return CourseEntitlement.objects.filter(
            student=user,
            subject=subject,
            is_active=True,
        ).exists()

    @staticmethod
    def _create_unique_order(**order_kwargs) -> Order:
        for _ in range(5):
            order_kwargs["order_number"] = generate_order_number()
            try:
                with transaction.atomic():
                    return Order.objects.create(**order_kwargs)
            except IntegrityError:
                continue
        raise EnrollmentDomainError("Could not allocate a unique order number. Please retry.")

    @classmethod
    def submit_wire_order(
        cls,
        student,
        subjects: list[Subject],
        payment_reference: str,
        remitting_bank: str = "",
        proof_notes: str = "",
        proof_file=None,
    ) -> Order:
        if not student or not getattr(student, "is_authenticated", False):
            raise EnrollmentPermissionError("Authentication is required to submit a bank wire order.")
        if not getattr(student, "is_active", True):
            raise EnrollmentPermissionError("Inactive accounts cannot submit bank wire orders.")

        if not subjects:
            raise EnrollmentDomainError("At least one subject must be selected for enrollment.")

        seen_ids = set()
        unique_subjects: list[Subject] = []
        for subj in subjects:
            if subj.id not in seen_ids:
                seen_ids.add(subj.id)
                unique_subjects.append(subj)

        inactive_subjects = [s.code for s in unique_subjects if s.status != SubjectStatus.ACTIVE]
        if inactive_subjects:
            raise EnrollmentDomainError(
                f"Cannot submit enrollment order for non-active subject(s): {', '.join(inactive_subjects)}."
            )

        cleaned_ref = (payment_reference or "").strip()
        if not cleaned_ref:
            raise EnrollmentDomainError("Bank wire payment reference is required.")
        if len(cleaned_ref) > 120:
            raise EnrollmentDomainError("Payment reference cannot exceed 120 characters.")

        with transaction.atomic():
            already_active = list(
                CourseEntitlement.objects.filter(
                    student=student,
                    subject__in=unique_subjects,
                    is_active=True,
                ).values_list("subject__code", flat=True)
            )
            if already_active:
                raise EnrollmentDomainError(
                    f"You already hold active enrollment access for: {', '.join(sorted(already_active))}."
                )

            existing_pending = list(
                Order.objects.filter(
                    student=student,
                    status=OrderStatus.PENDING_APPROVAL,
                    subjects__in=unique_subjects,
                )
                .values_list("subjects__code", flat=True)
                .distinct()
            )
            if existing_pending:
                matched_codes = sorted(set(existing_pending) & {s.code for s in unique_subjects})
                raise EnrollmentDomainError(
                    f"A pending bank wire order is already awaiting registrar review for: "
                    f"{', '.join(matched_codes)}."
                )

            total_eur = sum((Decimal(str(s.price)) for s in unique_subjects), Decimal("0.00"))

            order = cls._create_unique_order(
                student=student,
                total_amount=total_eur,
                currency="EUR",
                status=OrderStatus.PENDING_APPROVAL,
                payment_reference=cleaned_ref,
                remitting_bank=(remitting_bank or "").strip(),
                proof_notes=(proof_notes or "").strip(),
                proof_file=proof_file,
            )
            order.subjects.set(unique_subjects)

            subject_titles = [s.title for s in unique_subjects]
            dispatch_task_on_commit(
                send_wire_submitted_email_task,
                student.email,
                student.full_name,
                order.order_number,
                f"{total_eur:.2f}",
                cleaned_ref,
                subject_titles,
            )
            return order

    @classmethod
    def _reconcile_student_pending_orders_for_subject(
        cls,
        admin,
        student,
        subject: Subject,
        now,
    ) -> tuple[Order | None, list[str]]:
        """
        Inspect pending orders for (student, subject). Return the matched pending order
        (for source_order / wire reference provenance) and transition any pending order
        to COMPLETED once all subjects in that order have active entitlements for the student.
        """
        pending_orders = list(
            Order.objects.select_for_update()
            .filter(
                student=student,
                status=OrderStatus.PENDING_APPROVAL,
                subjects=subject,
            )
            .prefetch_related("subjects")
            .order_by("-created_at")
        )
        if not pending_orders:
            return None, []

        active_subject_ids = set(
            CourseEntitlement.objects.filter(
                student=student,
                is_active=True,
            ).values_list("subject_id", flat=True)
        )

        matched_order = pending_orders[0]
        completed_numbers: list[str] = []

        for ord_obj in pending_orders:
            order_subject_ids = {s.id for s in ord_obj.subjects.all()}
            if order_subject_ids and order_subject_ids.issubset(active_subject_ids):
                ord_obj.status = OrderStatus.COMPLETED
                ord_obj.reviewed_by = admin
                ord_obj.reviewed_at = now
                ord_obj.rejection_reason = ""
                ord_obj.save(
                    update_fields=[
                        "status",
                        "reviewed_by",
                        "reviewed_at",
                        "rejection_reason",
                        "updated_at",
                    ]
                )
                completed_numbers.append(ord_obj.order_number)

        return matched_order, completed_numbers

    @classmethod
    def grant_access_batch(
        cls,
        admin,
        subject: Subject,
        students: list,
        notes: str = "",
    ) -> dict:
        if not students:
            raise EnrollmentDomainError("At least one student must be specified to grant access.")

        deduped_students = []
        seen = set()
        for stu in students:
            if stu.id not in seen:
                seen.add(stu.id)
                deduped_students.append(stu)

        non_students = [u.email for u in deduped_students if u.role != UserRole.STUDENT]
        if non_students:
            raise EnrollmentDomainError(
                f"Course entitlements can only be granted to STUDENT accounts (invalid: {', '.join(non_students)})."
            )

        now = timezone.now()
        entitlement_ids: list[str] = []
        all_completed_orders: list[str] = []

        with transaction.atomic():
            for stu in deduped_students:
                entitlement, _ = CourseEntitlement.objects.update_or_create(
                    student=stu,
                    subject=subject,
                    defaults={
                        "is_active": True,
                        "granted_by": admin,
                        "granted_at": now,
                        "revoked_by": None,
                        "revoked_at": None,
                    },
                )

                matched_order, completed_orders = cls._reconcile_student_pending_orders_for_subject(
                    admin=admin,
                    student=stu,
                    subject=subject,
                    now=now,
                )

                if matched_order and entitlement.source_order_id != matched_order.id:
                    entitlement.source_order = matched_order
                    entitlement.save(update_fields=["source_order", "updated_at"])

                wire_ref = ""
                if matched_order:
                    wire_ref = matched_order.payment_reference
                elif entitlement.source_order:
                    wire_ref = entitlement.source_order.payment_reference

                EntitlementAuditLog.objects.create(
                    action=EntitlementAction.GRANTED,
                    admin=admin,
                    admin_email=admin.email,
                    student=stu,
                    student_email=stu.email,
                    subject=subject,
                    subject_code=subject.code,
                    order=matched_order or entitlement.source_order,
                    payment_reference=wire_ref,
                    notes=(notes or "").strip(),
                )

                entitlement_ids.append(str(entitlement.id))
                all_completed_orders.extend(completed_orders)

                dispatch_task_on_commit(
                    send_enrollment_granted_email_task,
                    stu.email,
                    stu.full_name,
                    [subject.title],
                    completed_orders or None,
                )

        return {
            "subject_id": str(subject.id),
            "subject_code": subject.code,
            "subject_title": subject.title,
            "granted_count": len(deduped_students),
            "reconciled_orders_count": len(all_completed_orders),
            "completed_order_numbers": all_completed_orders,
            "entitlement_ids": entitlement_ids,
        }

    @classmethod
    def revoke_access_batch(
        cls,
        admin,
        subject: Subject,
        students: list,
        notes: str = "",
    ) -> dict:
        if not students:
            raise EnrollmentDomainError("At least one student must be specified to revoke access.")

        deduped_students = []
        seen = set()
        for stu in students:
            if stu.id not in seen:
                seen.add(stu.id)
                deduped_students.append(stu)

        now = timezone.now()
        revoked_ids: list[str] = []

        with transaction.atomic():
            for stu in deduped_students:
                entitlement = (
                    CourseEntitlement.objects.select_for_update()
                    .select_related("source_order")
                    .filter(student=stu, subject=subject, is_active=True)
                    .first()
                )
                if not entitlement:
                    raise EnrollmentDomainError(
                        f"Student '{stu.email}' does not currently hold active access for '{subject.code}'."
                    )

                entitlement.is_active = False
                entitlement.revoked_by = admin
                entitlement.revoked_at = now
                entitlement.save(update_fields=["is_active", "revoked_by", "revoked_at", "updated_at"])

                wire_ref = entitlement.source_order.payment_reference if entitlement.source_order else ""
                EntitlementAuditLog.objects.create(
                    action=EntitlementAction.REVOKED,
                    admin=admin,
                    admin_email=admin.email,
                    student=stu,
                    student_email=stu.email,
                    subject=subject,
                    subject_code=subject.code,
                    order=entitlement.source_order,
                    payment_reference=wire_ref,
                    notes=(notes or "").strip(),
                )
                revoked_ids.append(str(entitlement.id))

        return {
            "subject_id": str(subject.id),
            "subject_code": subject.code,
            "subject_title": subject.title,
            "revoked_count": len(revoked_ids),
            "revoked_entitlement_ids": revoked_ids,
        }

    @classmethod
    def approve_order(cls, admin, order_id, notes: str = "") -> Order:
        now = timezone.now()
        with transaction.atomic():
            order = (
                Order.objects.select_for_update()
                .select_related("student")
                .prefetch_related("subjects")
                .get(pk=order_id)
            )
            if order.status != OrderStatus.PENDING_APPROVAL:
                raise EnrollmentDomainError(
                    f"Only PENDING_APPROVAL orders can be approved (current status: {order.status})."
                )

            order_subjects = list(order.subjects.all())
            if not order_subjects:
                raise EnrollmentDomainError("Order has no attached curriculum subjects to approve.")

            for subj in order_subjects:
                CourseEntitlement.objects.update_or_create(
                    student=order.student,
                    subject=subj,
                    defaults={
                        "is_active": True,
                        "source_order": order,
                        "granted_by": admin,
                        "granted_at": now,
                        "revoked_by": None,
                        "revoked_at": None,
                    },
                )
                EntitlementAuditLog.objects.create(
                    action=EntitlementAction.GRANTED,
                    admin=admin,
                    admin_email=admin.email,
                    student=order.student,
                    student_email=order.student.email,
                    subject=subj,
                    subject_code=subj.code,
                    order=order,
                    payment_reference=order.payment_reference,
                    notes=(notes or f"Order {order.order_number} approved").strip(),
                )

            order.status = OrderStatus.COMPLETED
            order.reviewed_by = admin
            order.reviewed_at = now
            order.rejection_reason = ""
            order.save(
                update_fields=[
                    "status",
                    "reviewed_by",
                    "reviewed_at",
                    "rejection_reason",
                    "updated_at",
                ]
            )

            # Also complete any other pending orders of this student whose subjects are now fully active
            active_subject_ids = set(
                CourseEntitlement.objects.filter(
                    student=order.student,
                    is_active=True,
                ).values_list("subject_id", flat=True)
            )
            other_pending = (
                Order.objects.select_for_update()
                .filter(student=order.student, status=OrderStatus.PENDING_APPROVAL)
                .exclude(pk=order.pk)
                .prefetch_related("subjects")
            )
            for other in other_pending:
                other_subj_ids = {s.id for s in other.subjects.all()}
                if other_subj_ids and other_subj_ids.issubset(active_subject_ids):
                    other.status = OrderStatus.COMPLETED
                    other.reviewed_by = admin
                    other.reviewed_at = now
                    other.save(update_fields=["status", "reviewed_by", "reviewed_at", "updated_at"])

            dispatch_task_on_commit(
                send_enrollment_granted_email_task,
                order.student.email,
                order.student.full_name,
                [s.title for s in order_subjects],
                [order.order_number],
            )
            return order

    @classmethod
    def reject_order(cls, admin, order_id, rejection_reason: str = "") -> Order:
        now = timezone.now()
        cleaned_reason = (rejection_reason or "Bank wire transfer could not be verified.").strip()

        with transaction.atomic():
            order = (
                Order.objects.select_for_update()
                .select_related("student")
                .prefetch_related("subjects")
                .get(pk=order_id)
            )
            if order.status != OrderStatus.PENDING_APPROVAL:
                raise EnrollmentDomainError(
                    f"Only PENDING_APPROVAL orders can be rejected (current status: {order.status})."
                )

            order_subjects = list(order.subjects.all())
            primary_subject = order_subjects[0] if len(order_subjects) == 1 else None

            order.status = OrderStatus.REJECTED
            order.reviewed_by = admin
            order.reviewed_at = now
            order.rejection_reason = cleaned_reason
            order.save(
                update_fields=[
                    "status",
                    "reviewed_by",
                    "reviewed_at",
                    "rejection_reason",
                    "updated_at",
                ]
            )

            EntitlementAuditLog.objects.create(
                action=EntitlementAction.ORDER_REJECTED,
                admin=admin,
                admin_email=admin.email,
                student=order.student,
                student_email=order.student.email,
                subject=primary_subject,
                subject_code=primary_subject.code if primary_subject else "",
                order=order,
                payment_reference=order.payment_reference,
                notes=cleaned_reason,
            )

            dispatch_task_on_commit(
                send_order_rejected_email_task,
                order.student.email,
                order.student.full_name,
                order.order_number,
                cleaned_reason,
                [s.title for s in order_subjects],
            )
            return order

    @classmethod
    def provision_student_and_enroll(
        cls,
        admin,
        email: str,
        full_name: str,
        place_of_birth_country: str,
        phone: str = "",
        password: str | None = None,
        initial_subject: Subject | None = None,
    ) -> tuple:
        cleaned_email = (email or "").strip().lower()
        cleaned_name = (full_name or "").strip()
        cleaned_country = (place_of_birth_country or "").strip()
        cleaned_phone = (phone or "").strip()

        if not cleaned_email:
            raise EnrollmentDomainError("Student email address is required.")
        if not cleaned_name:
            raise EnrollmentDomainError("Student full name is required.")
        if not cleaned_country:
            raise EnrollmentDomainError("Place of birth country is required for EASA registration.")

        with transaction.atomic():
            if User.objects.filter(email__iexact=cleaned_email).exists():
                raise EnrollmentDomainError(
                    f"A user account with email '{cleaned_email}' already exists."
                )

            raw_password = password if (password and password.strip()) else f"Trin!{secrets.token_urlsafe(12)}9aA"
            student = User.objects.create_user(
                email=cleaned_email,
                password=raw_password,
                full_name=cleaned_name,
                place_of_birth_country=cleaned_country,
                phone=cleaned_phone,
                role=UserRole.STUDENT,
            )

            entitlement = None
            if initial_subject is not None:
                if initial_subject.status != SubjectStatus.ACTIVE:
                    raise EnrollmentDomainError(
                        f"Cannot enroll provisioned student into non-active subject '{initial_subject.code}'."
                    )
                cls.grant_access_batch(
                    admin=admin,
                    subject=initial_subject,
                    students=[student],
                    notes="Manual registrar student provisioning",
                )
                entitlement = CourseEntitlement.objects.get(
                    student=student,
                    subject=initial_subject,
                )

            return student, entitlement

    @classmethod
    def build_access_matrix(
        cls,
        selected_subject_id=None,
        category: str | None = None,
        search_no_access: str = "",
        search_has_access: str = "",
    ) -> dict:
        """
        Build the 3-column Grant Access workspace data in constant query count:
        Column 1: Subjects list (with enrolled_count & pending_orders_count)
        Column 2: No-access students (with pending wire badges prioritized first)
        Column 3: Has-access students (with entitlement metadata & revocation targets)
        """
        subjects_qs = Subject.objects.annotate(
            enrolled_count=Count(
                "entitlements",
                filter=Q(entitlements__is_active=True, entitlements__student__is_active=True),
                distinct=True,
            ),
            pending_orders_count=Count(
                "orders",
                filter=Q(orders__status=OrderStatus.PENDING_APPROVAL),
                distinct=True,
            ),
        ).order_by("category", "code")

        if category in ("course", "module"):
            filtered_subjects = list(subjects_qs.filter(category=category))
        else:
            filtered_subjects = list(subjects_qs)

        selected_subject = None
        if selected_subject_id:
            selected_subject = subjects_qs.get(pk=selected_subject_id)
        elif filtered_subjects:
            selected_subject = next(
                (s for s in filtered_subjects if s.category == "course"),
                filtered_subjects[0],
            )

        column1_subjects = [
            {
                "id": str(s.id),
                "code": s.code,
                "title": s.title,
                "category": s.category,
                "subcategory": s.subcategory,
                "price": f"{s.price:.2f}",
                "status": s.status,
                "icon": s.icon,
                "enrolled_count": s.enrolled_count,
                "pending_orders_count": s.pending_orders_count,
            }
            for s in filtered_subjects
        ]

        if selected_subject is None:
            return {
                "selected_subject": None,
                "subjects": column1_subjects,
                "no_access_students": [],
                "has_access_students": [],
            }

        students = list(
            User.objects.filter(role=UserRole.STUDENT, is_active=True).order_by("full_name", "email")
        )

        active_entitlements = {
            ent.student_id: ent
            for ent in CourseEntitlement.objects.filter(
                subject=selected_subject,
                is_active=True,
            ).select_related("granted_by", "source_order")
        }

        pending_orders_by_student = {}
        for ord_obj in (
            Order.objects.filter(
                subjects=selected_subject,
                status=OrderStatus.PENDING_APPROVAL,
            )
            .order_by("-created_at")
        ):
            # Preserve latest pending order if multiple existed historically
            pending_orders_by_student.setdefault(ord_obj.student_id, ord_obj)

        q_no = (search_no_access or "").strip().lower()
        q_has = (search_has_access or "").strip().lower()

        no_access_list = []
        has_access_list = []

        for stu in students:
            ent = active_entitlements.get(stu.id)
            if ent is not None:
                if q_has and q_has not in stu.full_name.lower() and q_has not in stu.email.lower():
                    continue
                has_access_list.append(
                    {
                        "id": str(stu.id),
                        "email": stu.email,
                        "full_name": stu.full_name,
                        "phone": stu.phone,
                        "place_of_birth_country": stu.place_of_birth_country,
                        "entitlement_id": str(ent.id),
                        "granted_at": ent.granted_at.isoformat() if ent.granted_at else None,
                        "granted_by_email": ent.granted_by.email if ent.granted_by else None,
                        "payment_reference": (
                            ent.source_order.payment_reference if ent.source_order else ""
                        ),
                    }
                )
            else:
                if q_no and q_no not in stu.full_name.lower() and q_no not in stu.email.lower():
                    continue
                pending_ord = pending_orders_by_student.get(stu.id)
                no_access_list.append(
                    {
                        "id": str(stu.id),
                        "email": stu.email,
                        "full_name": stu.full_name,
                        "phone": stu.phone,
                        "place_of_birth_country": stu.place_of_birth_country,
                        "has_pending_order": pending_ord is not None,
                        "pending_order_id": str(pending_ord.id) if pending_ord else None,
                        "pending_order_number": pending_ord.order_number if pending_ord else None,
                        "pending_payment_reference": (
                            pending_ord.payment_reference if pending_ord else None
                        ),
                        "pending_remitting_bank": (
                            pending_ord.remitting_bank if pending_ord else None
                        ),
                        "pending_order_created_at": (
                            pending_ord.created_at.isoformat() if pending_ord else None
                        ),
                    }
                )

        # Sort candidates with pending wire receipts to the top of Column 2
        no_access_list.sort(
            key=lambda item: (0 if item["has_pending_order"] else 1, item["full_name"].lower())
        )

        return {
            "selected_subject": {
                "id": str(selected_subject.id),
                "code": selected_subject.code,
                "title": selected_subject.title,
                "category": selected_subject.category,
                "subcategory": selected_subject.subcategory,
                "price": f"{selected_subject.price:.2f}",
                "status": selected_subject.status,
                "enrolled_count": selected_subject.enrolled_count,
                "pending_orders_count": selected_subject.pending_orders_count,
            },
            "subjects": column1_subjects,
            "no_access_students": no_access_list,
            "has_access_students": has_access_list,
        }
