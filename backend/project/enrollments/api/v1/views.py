import uuid
from decimal import Decimal

import django_filters
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Count, Q, Sum
from django.http import Http404
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters, mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from project.core.paginations import PageNumberPagination
from project.curriculum.models import Subject
from project.enrollments.models import (
    CourseEntitlement,
    EntitlementAction,
    EntitlementAuditLog,
    Order,
    OrderStatus,
)
from project.enrollments.services import (
    OFFICIAL_BANK_DETAILS,
    EnrollmentDomainError,
    EnrollmentPermissionError,
    EnrollmentService,
    generate_suggested_wire_reference,
)

from .permissions import (
    IsAdminOnly,
    IsAuthenticatedActiveUser,
    IsStudentOnly,
    is_admin_user,
)
from .serializers import (
    CourseEntitlementSerializer,
    EntitlementAuditLogSerializer,
    GrantRevokeAccessInputSerializer,
    OrderApproveInputSerializer,
    OrderRejectInputSerializer,
    OrderSerializer,
    ProvisionStudentInputSerializer,
    WireOrderSubmitSerializer,
)


def _safe_uuid_filter(queryset, lookup_field: str, value):
    try:
        uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        return queryset.none()
    return queryset.filter(**{lookup_field: value})


def _safe_bool_filter(queryset, lookup_field: str, value):
    normalized = str(value).strip().lower()
    if normalized in ("true", "1"):
        return queryset.filter(**{lookup_field: True})
    if normalized in ("false", "0"):
        return queryset.filter(**{lookup_field: False})
    return queryset.none()


class EnrollmentsPagination(PageNumberPagination):
    """Standard pagination for enrollments domain (default 50, max 100)."""

    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 100


class EnrollmentsRootView(APIView):
    """Preserves Phase 1 root scaffold endpoint verification at /api/v1/enrollments/."""

    permission_classes = [AllowAny]

    def get(self, request):
        return Response(
            {
                "module": "enrollments",
                "status": "scaffolded",
                "version": "v1",
                "description": "Student Course & Module Enrollments and Progress domain",
            }
        )


class BankDetailsView(APIView):
    """
    Returns official Trinity Aviation Academy EUR (€) bank wire coordinates and a
    candidate-specific suggested wire narration reference (REQ-FUNC-011).
    """

    permission_classes = [IsAuthenticatedActiveUser]

    def get(self, request):
        return Response(
            {
                **OFFICIAL_BANK_DETAILS,
                "suggested_reference": generate_suggested_wire_reference(request.user),
            },
            status=status.HTTP_200_OK,
        )


class OrderFilter(django_filters.FilterSet):
    status = django_filters.CharFilter(method="filter_status")
    student = django_filters.CharFilter(method="filter_student")
    subject = django_filters.CharFilter(method="filter_subject")

    class Meta:
        model = Order
        fields = ["status", "student", "subject"]

    def filter_status(self, queryset, name, value):
        val = str(value).strip().upper()
        if val not in OrderStatus.values:
            return queryset.none()
        return queryset.filter(status=val)

    def filter_student(self, queryset, name, value):
        return _safe_uuid_filter(queryset, "student_id", value)

    def filter_subject(self, queryset, name, value):
        return _safe_uuid_filter(queryset, "subjects__id", value).distinct()


class CourseEntitlementFilter(django_filters.FilterSet):
    student = django_filters.CharFilter(method="filter_student")
    subject = django_filters.CharFilter(method="filter_subject")
    category = django_filters.CharFilter(field_name="subject__category", lookup_expr="exact")
    is_active = django_filters.CharFilter(method="filter_is_active")

    class Meta:
        model = CourseEntitlement
        fields = ["student", "subject", "category", "is_active"]

    def filter_student(self, queryset, name, value):
        return _safe_uuid_filter(queryset, "student_id", value)

    def filter_subject(self, queryset, name, value):
        return _safe_uuid_filter(queryset, "subject_id", value)

    def filter_is_active(self, queryset, name, value):
        return _safe_bool_filter(queryset, "is_active", value)


class EntitlementAuditLogFilter(django_filters.FilterSet):
    action = django_filters.CharFilter(method="filter_action")
    student = django_filters.CharFilter(method="filter_student")
    admin = django_filters.CharFilter(method="filter_admin")
    subject = django_filters.CharFilter(method="filter_subject")
    order = django_filters.CharFilter(method="filter_order")

    class Meta:
        model = EntitlementAuditLog
        fields = ["action", "student", "admin", "subject", "order"]

    def filter_action(self, queryset, name, value):
        val = str(value).strip().upper()
        if val not in EntitlementAction.values:
            return queryset.none()
        return queryset.filter(action=val)

    def filter_student(self, queryset, name, value):
        return _safe_uuid_filter(queryset, "student_id", value)

    def filter_admin(self, queryset, name, value):
        return _safe_uuid_filter(queryset, "admin_id", value)

    def filter_subject(self, queryset, name, value):
        return _safe_uuid_filter(queryset, "subject_id", value)

    def filter_order(self, queryset, name, value):
        return _safe_uuid_filter(queryset, "order_id", value)


class OrderViewSet(
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    mixins.ListModelMixin,
    viewsets.GenericViewSet,
):
    """
    Bank Wire Order ledger & workflow ViewSet.
    - Students: Submit bank wire transfer confirmations (/orders/ or /orders/submit-wire/),
      list/inspect their own orders & completion certificates (/orders/my-orders/).
    - Administrators: View/filter all candidate wire orders, inspect KPI summary (/orders/summary/),
      and approve (/orders/{id}/approve/) or reject (/orders/{id}/reject/) pending orders.
    - Raw PUT, PATCH, DELETE are disabled to protect financial reconciliation integrity.
    """

    permission_classes = [IsAuthenticatedActiveUser]
    pagination_class = EnrollmentsPagination
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    serializer_class = OrderSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_class = OrderFilter
    search_fields = [
        "order_number",
        "payment_reference",
        "remitting_bank",
        "student__full_name",
        "student__email",
        "subjects__code",
        "subjects__title",
    ]
    ordering_fields = ["created_at", "total_amount", "reviewed_at"]
    ordering = ["-created_at"]

    def get_permissions(self):
        if self.action in ("create", "submit_wire"):
            return [IsStudentOnly()]
        if self.action in ("approve", "reject"):
            return [IsAdminOnly()]
        return [IsAuthenticatedActiveUser()]

    def get_queryset(self):
        qs = (
            Order.objects.select_related("student", "reviewed_by")
            .prefetch_related("subjects")
            .distinct()
        )
        if is_admin_user(getattr(self.request, "user", None)):
            return qs.all()
        return qs.filter(student=self.request.user)

    def get_object(self):
        try:
            return super().get_object()
        except (DjangoValidationError, ValueError):
            raise Http404("Invalid order identifier.")

    def _handle_wire_submission(self, request):
        input_ser = WireOrderSubmitSerializer(data=request.data)
        input_ser.is_valid(raise_exception=True)
        vdata = input_ser.validated_data

        try:
            order = EnrollmentService.submit_wire_order(
                student=request.user,
                subjects=vdata["resolved_subjects"],
                payment_reference=vdata["payment_reference"],
                remitting_bank=vdata.get("remitting_bank", ""),
                proof_notes=vdata.get("proof_notes", ""),
                proof_file=vdata.get("proof_file"),
            )
        except EnrollmentPermissionError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except EnrollmentDomainError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        order_reloaded = (
            Order.objects.select_related("student", "reviewed_by")
            .prefetch_related("subjects")
            .get(pk=order.pk)
        )
        return Response(
            OrderSerializer(order_reloaded, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )

    def create(self, request, *args, **kwargs):
        return self._handle_wire_submission(request)

    @action(detail=False, methods=["post"], url_path="submit-wire")
    def submit_wire(self, request):
        """Canonical wire transfer proof & reference submission endpoint."""
        return self._handle_wire_submission(request)

    @action(detail=False, methods=["get"], url_path="my-orders")
    def my_orders(self, request):
        """List authenticated candidate's own purchase orders and certificate payloads."""
        qs = (
            Order.objects.select_related("student", "reviewed_by")
            .prefetch_related("subjects")
            .filter(student=request.user)
            .order_by("-created_at")
        )
        filtered = self.filter_queryset(qs)
        page = self.paginate_queryset(filtered)
        if page is not None:
            serializer = OrderSerializer(page, many=True, context={"request": request})
            return self.get_paginated_response(serializer.data)
        serializer = OrderSerializer(filtered, many=True, context={"request": request})
        return Response(serializer.data, status=status.HTTP_200_OK)

    @action(detail=False, methods=["get"], url_path="summary")
    def summary(self, request):
        """Aggregated EUR (€) tuition & order approval KPI telemetry."""
        qs = self.filter_queryset(self.get_queryset())
        stats = qs.aggregate(
            total=Count("id", distinct=True),
            pending=Count("id", filter=Q(status=OrderStatus.PENDING_APPROVAL), distinct=True),
            completed=Count("id", filter=Q(status=OrderStatus.COMPLETED), distinct=True),
            rejected=Count("id", filter=Q(status=OrderStatus.REJECTED), distinct=True),
            settled_eur=Sum("total_amount", filter=Q(status=OrderStatus.COMPLETED)),
            pending_eur=Sum("total_amount", filter=Q(status=OrderStatus.PENDING_APPROVAL)),
        )
        settled = stats["settled_eur"] or Decimal("0.00")
        pending_amt = stats["pending_eur"] or Decimal("0.00")

        ent_qs = CourseEntitlement.objects.filter(is_active=True)
        if not is_admin_user(request.user):
            ent_qs = ent_qs.filter(student=request.user)

        return Response(
            {
                "currency": "EUR",
                "total_orders": stats["total"] or 0,
                "pending_orders": stats["pending"] or 0,
                "completed_orders": stats["completed"] or 0,
                "rejected_orders": stats["rejected"] or 0,
                "settled_revenue_eur": f"{settled:.2f}",
                "pending_revenue_eur": f"{pending_amt:.2f}",
                "active_entitlements": ent_qs.count(),
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=["post"], url_path="approve")
    def approve(self, request, pk=None):
        """Atomically approve a PENDING_APPROVAL order and grant all attached subject entitlements."""
        order = self.get_object()
        if not isinstance(request.data, dict):
            return Response(
                {"detail": "Request body must be a JSON object."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        input_ser = OrderApproveInputSerializer(data=request.data)
        input_ser.is_valid(raise_exception=True)

        try:
            approved = EnrollmentService.approve_order(
                admin=request.user,
                order_id=order.id,
                notes=input_ser.validated_data.get("notes", ""),
            )
        except EnrollmentDomainError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        reloaded = (
            Order.objects.select_related("student", "reviewed_by")
            .prefetch_related("subjects")
            .get(pk=approved.pk)
        )
        return Response(
            OrderSerializer(reloaded, context={"request": request}).data,
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=["post"], url_path="reject")
    def reject(self, request, pk=None):
        """Atomically reject an invalid or unverified PENDING_APPROVAL wire order."""
        order = self.get_object()
        if not isinstance(request.data, dict):
            return Response(
                {"detail": "Request body must be a JSON object."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        input_ser = OrderRejectInputSerializer(data=request.data)
        input_ser.is_valid(raise_exception=True)

        try:
            rejected = EnrollmentService.reject_order(
                admin=request.user,
                order_id=order.id,
                rejection_reason=input_ser.validated_data.get("rejection_reason", ""),
            )
        except EnrollmentDomainError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        reloaded = (
            Order.objects.select_related("student", "reviewed_by")
            .prefetch_related("subjects")
            .get(pk=rejected.pk)
        )
        return Response(
            OrderSerializer(reloaded, context={"request": request}).data,
            status=status.HTTP_200_OK,
        )


class CourseEntitlementViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Read-only CourseEntitlement roster ViewSet.
    Mutations occur strictly through audited /grant-access/, /revoke-access/, or /orders/{id}/approve/.
    """

    permission_classes = [IsAuthenticatedActiveUser]
    pagination_class = EnrollmentsPagination
    serializer_class = CourseEntitlementSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_class = CourseEntitlementFilter
    search_fields = [
        "student__full_name",
        "student__email",
        "subject__code",
        "subject__title",
    ]
    ordering_fields = ["granted_at", "created_at"]
    ordering = ["-granted_at"]

    def get_queryset(self):
        qs = CourseEntitlement.objects.select_related(
            "student",
            "subject",
            "source_order",
            "granted_by",
            "revoked_by",
        )
        if is_admin_user(getattr(self.request, "user", None)):
            return qs.all()
        return qs.filter(student=self.request.user)

    def get_object(self):
        try:
            return super().get_object()
        except (DjangoValidationError, ValueError):
            raise Http404("Invalid course entitlement identifier.")


class MyEntitlementsView(APIView):
    """Returns the authenticated student's active CourseEntitlement list."""

    permission_classes = [IsAuthenticatedActiveUser]

    def get(self, request):
        entitlements = (
            CourseEntitlement.objects.select_related(
                "student",
                "subject",
                "source_order",
                "granted_by",
                "revoked_by",
            )
            .filter(student=request.user, is_active=True)
            .order_by("subject__category", "subject__code")
        )
        serializer = CourseEntitlementSerializer(
            entitlements, many=True, context={"request": request}
        )
        return Response(serializer.data, status=status.HTTP_200_OK)


class CheckSubjectAccessView(APIView):
    """
    Checks whether the authenticated user holds active access or a pending wire order
    for a target curriculum Subject (?subject=<uuid>).
    """

    permission_classes = [IsAuthenticatedActiveUser]

    def get(self, request):
        raw_subject = request.query_params.get("subject", "").strip()
        if not raw_subject:
            return Response(
                {"subject": ["Query parameter 'subject' (UUID) is required."]},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            uuid.UUID(raw_subject)
            subject = Subject.objects.get(pk=raw_subject)
        except (ValueError, DjangoValidationError, Subject.DoesNotExist):
            raise Http404("Subject not found.")

        has_access = EnrollmentService.user_has_active_entitlement(request.user, subject)
        has_pending = Order.objects.filter(
            student=request.user,
            subjects=subject,
            status=OrderStatus.PENDING_APPROVAL,
        ).exists()

        return Response(
            {
                "subject_id": str(subject.id),
                "subject_code": subject.code,
                "has_access": has_access,
                "has_pending_order": has_pending,
            },
            status=status.HTTP_200_OK,
        )


class AccessMatrixView(APIView):
    """
    Powers the Administrator 3-Column Grant Access Matrix (REQ-INT-005):
    Column 1: Subjects list (?category=course|module)
    Column 2: No Access students (with pending bank wire badges sorted to top)
    Column 3: Has Access active roster
    """

    permission_classes = [IsAdminOnly]

    def get(self, request):
        raw_subject_id = request.query_params.get("subject", "").strip() or None
        if raw_subject_id is not None:
            try:
                uuid.UUID(raw_subject_id)
            except ValueError:
                raise Http404("Invalid subject identifier.")

        raw_category = request.query_params.get("category", "").strip().lower() or None
        if raw_category in ("courses", "course"):
            category = "course"
        elif raw_category in ("modules", "module"):
            category = "module"
        else:
            category = None

        search_no = request.query_params.get("search_no_access", "")
        search_has = request.query_params.get("search_has_access", "")

        try:
            matrix = EnrollmentService.build_access_matrix(
                selected_subject_id=raw_subject_id,
                category=category,
                search_no_access=search_no,
                search_has_access=search_has,
            )
        except Subject.DoesNotExist:
            raise Http404("Subject not found.")

        return Response(matrix, status=status.HTTP_200_OK)


class GrantAccessView(APIView):
    """
    Batch activates course entitlements and reconciles pending wire orders atomically (REQ-FUNC-013).
    """

    permission_classes = [IsAdminOnly]

    def post(self, request):
        if not isinstance(request.data, dict):
            return Response(
                {"detail": "Request body must be a JSON object."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        input_ser = GrantRevokeAccessInputSerializer(data=request.data)
        input_ser.is_valid(raise_exception=True)
        vdata = input_ser.validated_data

        try:
            result = EnrollmentService.grant_access_batch(
                admin=request.user,
                subject=vdata["subject"],
                students=vdata["resolved_students"],
                notes=vdata.get("notes", ""),
            )
        except EnrollmentDomainError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(result, status=status.HTTP_200_OK)


class RevokeAccessView(APIView):
    """
    Batch revokes active course entitlements and writes immutable audit log entries (REQ-FUNC-013).
    """

    permission_classes = [IsAdminOnly]

    def post(self, request):
        if not isinstance(request.data, dict):
            return Response(
                {"detail": "Request body must be a JSON object."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        input_ser = GrantRevokeAccessInputSerializer(data=request.data)
        input_ser.is_valid(raise_exception=True)
        vdata = input_ser.validated_data

        try:
            result = EnrollmentService.revoke_access_batch(
                admin=request.user,
                subject=vdata["subject"],
                students=vdata["resolved_students"],
                notes=vdata.get("notes", ""),
            )
        except EnrollmentDomainError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(result, status=status.HTTP_200_OK)


class ProvisionStudentView(APIView):
    """
    Manual registrar student provisioning with Place of Birth Country and optional
    immediate course enrollment (REQ-FUNC-018).
    """

    permission_classes = [IsAdminOnly]

    def post(self, request):
        if not isinstance(request.data, dict):
            return Response(
                {"detail": "Request body must be a JSON object."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        input_ser = ProvisionStudentInputSerializer(data=request.data)
        input_ser.is_valid(raise_exception=True)
        vdata = input_ser.validated_data

        try:
            student, entitlement = EnrollmentService.provision_student_and_enroll(
                admin=request.user,
                email=vdata["email"],
                full_name=vdata["full_name"],
                place_of_birth_country=vdata["place_of_birth_country"],
                phone=vdata.get("phone", ""),
                password=vdata.get("password") or None,
                initial_subject=vdata.get("initial_subject"),
            )
        except EnrollmentDomainError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {
                "student": {
                    "id": str(student.id),
                    "email": student.email,
                    "full_name": student.full_name,
                    "phone": student.phone,
                    "place_of_birth_country": student.place_of_birth_country,
                    "role": student.role,
                },
                "entitlement": (
                    CourseEntitlementSerializer(entitlement, context={"request": request}).data
                    if entitlement is not None
                    else None
                ),
            },
            status=status.HTTP_201_CREATED,
        )


class EntitlementAuditLogViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Immutable Financial & Entitlement Audit Ledger restricted to Administrators (REQ-OBS-002).
    """

    permission_classes = [IsAdminOnly]
    pagination_class = EnrollmentsPagination
    queryset = EntitlementAuditLog.objects.select_related(
        "admin", "student", "subject", "order"
    ).all()
    serializer_class = EntitlementAuditLogSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_class = EntitlementAuditLogFilter
    search_fields = [
        "student_email",
        "admin_email",
        "subject_code",
        "payment_reference",
        "notes",
    ]
    ordering_fields = ["created_at"]
    ordering = ["-created_at"]

    def get_object(self):
        try:
            return super().get_object()
        except (DjangoValidationError, ValueError):
            raise Http404("Invalid audit log identifier.")
