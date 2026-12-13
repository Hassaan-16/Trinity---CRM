import uuid

import django_filters
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Avg, Count, Q
from django.http import Http404
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from project.assessments.models import ExamSession, Question, Quiz, QuizAttempt
from project.assessments.services import (
    AssessmentDomainError,
    AssessmentPermissionError,
    QuizEngineService,
)
from project.core.paginations import PageNumberPagination

from .permissions import (
    IsAdminOnly,
    IsAdminOrAuthenticatedReadOnly,
    IsAuthenticatedActiveUser,
    is_admin_user,
)
from .serializers import (
    ExamSessionDetailSerializer,
    ExamSessionListSerializer,
    QuestionAdminSerializer,
    QuizAdminDetailSerializer,
    QuizAttemptDetailSerializer,
    QuizAttemptListSerializer,
    QuizCreateUpdateSerializer,
    QuizListSerializer,
    QuizStudentDetailSerializer,
    SessionAnswersInputSerializer,
)


def _safe_uuid_filter(queryset, lookup_field: str, value):
    """Filter by UUID safely; malformed UUIDs return empty queryset instead of HTTP 500."""
    try:
        uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        return queryset.none()
    return queryset.filter(**{lookup_field: value})


def _safe_bool_filter(queryset, lookup_field: str, value):
    """Filter boolean strings safely; unrecognized values return empty queryset."""
    normalized = str(value).strip().lower()
    if normalized in ("true", "1"):
        return queryset.filter(**{lookup_field: True})
    if normalized in ("false", "0"):
        return queryset.filter(**{lookup_field: False})
    return queryset.none()


class AssessmentsPagination(PageNumberPagination):
    """Standard pagination for assessments domain (default 50, max 100)."""

    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 100


class AssessmentsRootView(APIView):
    """Preserves Phase 1 root scaffold endpoint verification at /api/v1/assessments/."""

    permission_classes = [AllowAny]

    def get(self, request):
        return Response(
            {
                "module": "assessments",
                "status": "scaffolded",
                "version": "v1",
                "description": "Examination & Question Bank domain",
            }
        )


class QuizFilter(django_filters.FilterSet):
    subject = django_filters.CharFilter(method="filter_subject")
    category = django_filters.CharFilter(field_name="subject__category", lookup_expr="exact")
    is_active = django_filters.CharFilter(method="filter_is_active")

    class Meta:
        model = Quiz
        fields = ["subject", "category", "is_active"]

    def filter_subject(self, queryset, name, value):
        return _safe_uuid_filter(queryset, "subject_id", value)

    def filter_is_active(self, queryset, name, value):
        return _safe_bool_filter(queryset, "is_active", value)


class QuestionFilter(django_filters.FilterSet):
    quiz = django_filters.CharFilter(method="filter_quiz")
    subject = django_filters.CharFilter(method="filter_subject")
    is_active = django_filters.CharFilter(method="filter_is_active")

    class Meta:
        model = Question
        fields = ["quiz", "subject", "is_active"]

    def filter_quiz(self, queryset, name, value):
        return _safe_uuid_filter(queryset, "quiz_id", value)

    def filter_subject(self, queryset, name, value):
        return _safe_uuid_filter(queryset, "quiz__subject_id", value)

    def filter_is_active(self, queryset, name, value):
        return _safe_bool_filter(queryset, "is_active", value)


class ExamSessionFilter(django_filters.FilterSet):
    quiz = django_filters.CharFilter(method="filter_quiz")
    subject = django_filters.CharFilter(method="filter_subject")
    student = django_filters.CharFilter(method="filter_student")
    is_submitted = django_filters.CharFilter(method="filter_is_submitted")

    class Meta:
        model = ExamSession
        fields = ["quiz", "subject", "student", "is_submitted"]

    def filter_quiz(self, queryset, name, value):
        return _safe_uuid_filter(queryset, "quiz_id", value)

    def filter_subject(self, queryset, name, value):
        return _safe_uuid_filter(queryset, "quiz__subject_id", value)

    def filter_student(self, queryset, name, value):
        return _safe_uuid_filter(queryset, "student_id", value)

    def filter_is_submitted(self, queryset, name, value):
        return _safe_bool_filter(queryset, "is_submitted", value)


class QuizAttemptFilter(django_filters.FilterSet):
    quiz = django_filters.CharFilter(method="filter_quiz")
    subject = django_filters.CharFilter(method="filter_subject")
    student = django_filters.CharFilter(method="filter_student")
    passed = django_filters.CharFilter(method="filter_passed")

    class Meta:
        model = QuizAttempt
        fields = ["quiz", "subject", "student", "passed"]

    def filter_quiz(self, queryset, name, value):
        return _safe_uuid_filter(queryset, "quiz_id", value)

    def filter_subject(self, queryset, name, value):
        return _safe_uuid_filter(queryset, "quiz__subject_id", value)

    def filter_student(self, queryset, name, value):
        return _safe_uuid_filter(queryset, "student_id", value)

    def filter_passed(self, queryset, name, value):
        return _safe_bool_filter(queryset, "passed", value)


class QuizViewSet(viewsets.ModelViewSet):
    """
    ViewSet for Quiz entities.
    - Students: Read-only access to active quiz metadata + POST start / start-attempt to launch a
      randomized ExamSession (strictly zero answer-key exposure).
    - Administrators: Full CRUD on quizzes (including dynamically editable question_count),
      full question bank detail inspection, and nested /questions/ management.
    """

    permission_classes = [IsAdminOrAuthenticatedReadOnly]
    pagination_class = AssessmentsPagination
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_class = QuizFilter
    search_fields = ["title", "description", "subject__code", "subject__title"]
    ordering_fields = ["created_at", "title", "time_limit_minutes", "question_count", "passing_score"]
    ordering = ["created_at"]

    def get_queryset(self):
        qs = Quiz.objects.select_related("subject").annotate(
            active_questions_count=Count(
                "questions",
                filter=Q(questions__is_active=True),
                distinct=True,
            )
        )
        if is_admin_user(getattr(self.request, "user", None)):
            return qs.prefetch_related("questions").all()
        return qs.filter(is_active=True)

    def get_serializer_class(self):
        if self.action in ["create", "update", "partial_update"]:
            return QuizCreateUpdateSerializer
        if self.action == "retrieve":
            if is_admin_user(getattr(self.request, "user", None)):
                return QuizAdminDetailSerializer
            return QuizStudentDetailSerializer
        return QuizListSerializer

    def get_object(self):
        try:
            return super().get_object()
        except (DjangoValidationError, ValueError):
            raise Http404("Invalid quiz identifier.")

    def _handle_start_session(self, request):
        quiz = self.get_object()
        try:
            session = QuizEngineService.start_exam_session(student=request.user, quiz=quiz)
        except AssessmentPermissionError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except AssessmentDomainError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        serializer = ExamSessionDetailSerializer(session, context={"request": request})
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @action(
        detail=True,
        methods=["post"],
        url_path="start",
        permission_classes=[IsAuthenticatedActiveUser],
    )
    def start(self, request, pk=None):
        """Start a timed randomized ExamSession (draws N questions without answer keys)."""
        return self._handle_start_session(request)

    @action(
        detail=True,
        methods=["post"],
        url_path="start-attempt",
        permission_classes=[IsAuthenticatedActiveUser],
    )
    def start_attempt(self, request, pk=None):
        """Alias route (/start-attempt/) starting a timed randomized ExamSession."""
        return self._handle_start_session(request)

    @action(
        detail=True,
        methods=["get", "post"],
        url_path="questions",
        permission_classes=[IsAdminOnly],
    )
    def questions(self, request, pk=None):
        """Admin-only nested Question Bank listing and creation for a specific Quiz."""
        quiz = self.get_object()
        if request.method == "POST":
            serializer = QuestionAdminSerializer(
                data=request.data,
                context={"request": request, "quiz": quiz},
            )
            serializer.is_valid(raise_exception=True)
            serializer.save(quiz=quiz)
            return Response(serializer.data, status=status.HTTP_201_CREATED)

        items = quiz.questions.all().order_by("order", "created_at")
        serializer = QuestionAdminSerializer(items, many=True, context={"request": request})
        return Response(serializer.data, status=status.HTTP_200_OK)


class QuestionViewSet(viewsets.ModelViewSet):
    """
    Master Question Bank CRUD ViewSet.
    Strictly restricted to Administrators across all HTTP verbs (REQ-SEC-004).
    """

    permission_classes = [IsAdminOnly]
    pagination_class = AssessmentsPagination
    queryset = Question.objects.select_related("quiz", "quiz__subject").all()
    serializer_class = QuestionAdminSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_class = QuestionFilter
    search_fields = ["text", "explanation", "quiz__title", "quiz__subject__code"]
    ordering_fields = ["order", "created_at"]
    ordering = ["order", "created_at"]

    def get_object(self):
        try:
            return super().get_object()
        except (DjangoValidationError, ValueError):
            raise Http404("Invalid question identifier.")


class ExamSessionViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Active and historical ExamSession endpoints.
    - Students can inspect ONLY their own sessions (sanitized questions, remaining timer, draft answers),
      auto-save progress (/save-progress/), and finalize for grading (/submit/).
    - Administrators can inspect all sessions for proctoring telemetry.
    """

    permission_classes = [IsAuthenticatedActiveUser]
    pagination_class = AssessmentsPagination
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_class = ExamSessionFilter
    ordering_fields = ["started_at", "expires_at", "submitted_at"]
    ordering = ["-started_at"]

    def get_queryset(self):
        qs = ExamSession.objects.select_related("quiz", "quiz__subject", "student")
        if is_admin_user(getattr(self.request, "user", None)):
            return qs.all()
        return qs.filter(student=self.request.user)

    def get_serializer_class(self):
        if self.action == "retrieve":
            return ExamSessionDetailSerializer
        return ExamSessionListSerializer

    def get_object(self):
        try:
            return super().get_object()
        except (DjangoValidationError, ValueError):
            raise Http404("Invalid exam session identifier.")

    @action(detail=True, methods=["patch", "post"], url_path="save-progress")
    def save_progress(self, request, pk=None):
        """Persist candidate's in-progress answers for browser refresh resilience (REQ-REL-002)."""
        session = self.get_object()
        if not isinstance(request.data, dict):
            return Response(
                {"detail": "Request body must be a JSON object."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        input_ser = SessionAnswersInputSerializer(data=request.data)
        input_ser.is_valid(raise_exception=True)

        try:
            updated_session = QuizEngineService.save_draft_progress(
                session_id=session.id,
                student=request.user,
                answers=input_ser.validated_data.get("answers"),
            )
        except AssessmentPermissionError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except AssessmentDomainError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            ExamSessionDetailSerializer(updated_session, context={"request": request}).data,
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=["post"], url_path="submit")
    def submit(self, request, pk=None):
        """
        Finalize and grade an ExamSession against the 75% EASA threshold, creating an
        immutable QuizAttempt record with item-by-item audit breakdown and explanations.
        """
        session = self.get_object()
        if not isinstance(request.data, dict):
            return Response(
                {"detail": "Request body must be a JSON object."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        input_ser = SessionAnswersInputSerializer(data=request.data)
        input_ser.is_valid(raise_exception=True)

        incoming_answers = request.data.get("answers") if "answers" in request.data else None

        try:
            attempt = QuizEngineService.submit_exam_session(
                session_id=session.id,
                student=request.user,
                answers=incoming_answers,
            )
        except AssessmentPermissionError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except AssessmentDomainError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            QuizAttemptDetailSerializer(attempt, context={"request": request}).data,
            status=status.HTTP_200_OK,
        )


class QuizAttemptViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Immutable Examination Audit Ledger (REQ-FUNC-016, REQ-OBS-001).
    - Administrators: View and filter all attempts across all candidates + KPI summary.
    - Students: View and inspect breakdowns strictly for their own completed attempts.
    - Write verbs (POST, PUT, PATCH, DELETE) are disabled to preserve regulatory audit integrity.
    """

    permission_classes = [IsAuthenticatedActiveUser]
    pagination_class = AssessmentsPagination
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_class = QuizAttemptFilter
    search_fields = [
        "student__full_name",
        "student__email",
        "quiz__title",
        "quiz__subject__code",
        "quiz__subject__title",
    ]
    ordering_fields = ["created_at", "score_percent", "time_spent_seconds"]
    ordering = ["-created_at"]

    def get_queryset(self):
        qs = QuizAttempt.objects.select_related("student", "quiz", "quiz__subject")
        if is_admin_user(getattr(self.request, "user", None)):
            return qs.all()
        return qs.filter(student=self.request.user)

    def get_serializer_class(self):
        if self.action == "retrieve":
            return QuizAttemptDetailSerializer
        return QuizAttemptListSerializer

    def get_object(self):
        try:
            return super().get_object()
        except (DjangoValidationError, ValueError):
            raise Http404("Invalid quiz attempt identifier.")

    @action(detail=False, methods=["get"], url_path="summary")
    def summary(self, request):
        """Return aggregated pass/fail KPI metrics over the user-scoped attempt ledger."""
        qs = self.filter_queryset(self.get_queryset())
        stats = qs.aggregate(
            total=Count("id"),
            passed_count=Count("id", filter=Q(passed=True)),
            avg_score=Avg("score_percent"),
        )
        total = stats["total"] or 0
        passed_count = stats["passed_count"] or 0
        failed_count = total - passed_count
        pass_rate = round((passed_count / total) * 100) if total > 0 else 0
        avg_score = round(float(stats["avg_score"] or 0.0), 2) if total > 0 else 0.0

        return Response(
            {
                "total_attempts": total,
                "passed_attempts": passed_count,
                "failed_attempts": failed_count,
                "pass_rate_percent": pass_rate,
                "average_score_percent": avg_score,
            },
            status=status.HTTP_200_OK,
        )
