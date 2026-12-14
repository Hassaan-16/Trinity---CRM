import logging

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction

logger = logging.getLogger("project")

DEFAULT_ACADEMY_FROM_EMAIL = "admissions@trinityaviation.com"


def _resolve_from_email() -> str:
    configured = getattr(settings, "DEFAULT_FROM_EMAIL", "") or ""
    if configured and "@" in configured and "webmaster@localhost" not in configured:
        return configured
    return DEFAULT_ACADEMY_FROM_EMAIL


@shared_task(name="enrollments.send_wire_submitted_email")
def send_wire_submitted_email_task(
    student_email: str,
    student_name: str,
    order_number: str,
    total_amount_eur: str,
    payment_reference: str,
    subject_titles: list[str],
) -> bool:
    """Notify candidate that their EUR bank wire submission was logged for registrar review."""
    subjects_formatted = "\n".join(f"  - {title}" for title in (subject_titles or []))
    subject_line = f"[Trinity Aviation Academy] Wire Order {order_number} Received (Pending Approval)"
    body = (
        f"Dear {student_name or 'Candidate'},\n\n"
        f"We have logged your bank wire transfer confirmation for Order #{order_number}.\n\n"
        f"Order Summary:\n"
        f"  Order Number: {order_number}\n"
        f"  Wire Reference: {payment_reference}\n"
        f"  Total Tuition: €{total_amount_eur} EUR\n"
        f"  Status: Pending Registrar Approval\n\n"
        f"Requested EASA Curriculum:\n{subjects_formatted}\n\n"
        f"Our Technical Registrar will reconcile your remittance and activate your study hub access.\n\n"
        f"Trinity Aviation Academy Admissions"
    )
    try:
        sent = send_mail(
            subject=subject_line,
            message=body,
            from_email=_resolve_from_email(),
            recipient_list=[student_email],
            fail_silently=False,
        )
        return bool(sent)
    except Exception as exc:  # pragma: no cover - defensive SMTP guard
        logger.warning("Failed to send wire submission email for %s: %s", order_number, exc)
        return False


@shared_task(name="enrollments.send_enrollment_granted_email")
def send_enrollment_granted_email_task(
    student_email: str,
    student_name: str,
    subject_titles: list[str],
    order_numbers: list[str] | None = None,
) -> bool:
    """Notify candidate that their course/module entitlement is active and unlocked."""
    subjects_formatted = "\n".join(f"  - {title}" for title in (subject_titles or []))
    order_clause = (
        f"Reconciled Order(s): {', '.join(order_numbers)}\n\n"
        if order_numbers
        else ""
    )
    subject_line = "[Trinity Aviation Academy] Course Access Activated"
    body = (
        f"Dear {student_name or 'Candidate'},\n\n"
        f"Your enrollment access has been verified and activated by the Academy Registrar.\n\n"
        f"{order_clause}"
        f"Unlocked EASA Curriculum:\n{subjects_formatted}\n\n"
        f"You may now log into the Student Portal to study technical handbooks, review notes, "
        f"and take randomized EASA Part-66 / Part-145 examination simulations.\n\n"
        f"Trinity Aviation Academy Registrar"
    )
    try:
        sent = send_mail(
            subject=subject_line,
            message=body,
            from_email=_resolve_from_email(),
            recipient_list=[student_email],
            fail_silently=False,
        )
        return bool(sent)
    except Exception as exc:  # pragma: no cover - defensive SMTP guard
        logger.warning("Failed to send enrollment activation email to %s: %s", student_email, exc)
        return False


@shared_task(name="enrollments.send_order_rejected_email")
def send_order_rejected_email_task(
    student_email: str,
    student_name: str,
    order_number: str,
    rejection_reason: str,
    subject_titles: list[str],
) -> bool:
    """Notify candidate when a pending wire order cannot be reconciled and is rejected."""
    subjects_formatted = "\n".join(f"  - {title}" for title in (subject_titles or []))
    subject_line = f"[Trinity Aviation Academy] Update Regarding Order {order_number}"
    body = (
        f"Dear {student_name or 'Candidate'},\n\n"
        f"Your bank wire submission for Order #{order_number} could not be verified and was marked Rejected.\n\n"
        f"Registrar Note: {rejection_reason}\n\n"
        f"Affected Curriculum:\n{subjects_formatted}\n\n"
        f"Please verify your transfer narration and submit an updated wire reference or contact admissions.\n\n"
        f"Trinity Aviation Academy Registrar"
    )
    try:
        sent = send_mail(
            subject=subject_line,
            message=body,
            from_email=_resolve_from_email(),
            recipient_list=[student_email],
            fail_silently=False,
        )
        return bool(sent)
    except Exception as exc:  # pragma: no cover - defensive SMTP guard
        logger.warning("Failed to send order rejection email for %s: %s", order_number, exc)
        return False


def enqueue_celery_task_safely(task_fn, *args, **kwargs):
    """
    Dispatch a Celery task asynchronously via .delay(), or execute eagerly/inline
    when CELERY_TASK_ALWAYS_EAGER is active or the Redis broker is unreachable in local dev.
    """
    if getattr(settings, "CELERY_TASK_ALWAYS_EAGER", False):
        return task_fn.apply(args=args, kwargs=kwargs)
    try:
        return task_fn.delay(*args, **kwargs)
    except Exception as exc:
        logger.warning(
            "Celery broker unreachable for %s (%s); falling back to synchronous execution.",
            getattr(task_fn, "name", str(task_fn)),
            exc,
        )
        return task_fn(*args, **kwargs)


def dispatch_task_on_commit(task_fn, *args, **kwargs) -> None:
    """Schedule a Celery notification task strictly after the enclosing DB transaction commits."""
    transaction.on_commit(lambda: enqueue_celery_task_safely(task_fn, *args, **kwargs))
