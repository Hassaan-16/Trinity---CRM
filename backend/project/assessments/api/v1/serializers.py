from django.db import transaction
from rest_framework import serializers

from project.assessments.models import ExamSession, Question, Quiz, QuizAttempt
from project.assessments.services import QuizEngineService
from project.curriculum.models import Subject


def _validate_strict_int(value, field_label: str, min_val: int | None = None, max_val: int | None = None) -> int:
    """Reject booleans and non-integers while enforcing numeric bounds."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise serializers.ValidationError(f"{field_label} must be an integer.")
    if min_val is not None and value < min_val:
        raise serializers.ValidationError(f"{field_label} must be at least {min_val}.")
    if max_val is not None and value > max_val:
        raise serializers.ValidationError(f"{field_label} must be at most {max_val}.")
    return value


def _validate_mcq_options(value) -> list[str]:
    """Enforce EASA Part-66 Appendix II standard: list of 4 non-empty option strings [A, B, C, D]."""
    if not isinstance(value, list) or len(value) != 4:
        raise serializers.ValidationError(
            "Question options must be a list of exactly 4 choices (A, B, C, D)."
        )
    cleaned = []
    for idx, opt in enumerate(value):
        if not isinstance(opt, str) or not opt.strip():
            raise serializers.ValidationError(
                f"Option {chr(65 + idx)} must be a non-empty string."
            )
        cleaned.append(opt.strip())
    return cleaned


class StrictIntField(serializers.Field):
    """Integer field that strictly rejects booleans, floats, and non-integer types."""

    def __init__(self, label_name: str, min_val: int | None = None, max_val: int | None = None, **kwargs):
        self.label_name = label_name
        self.min_val = min_val
        self.max_val = max_val
        super().__init__(**kwargs)

    def to_representation(self, value):
        return int(value)

    def to_internal_value(self, data):
        if isinstance(data, bool):
            raise serializers.ValidationError(f"{self.label_name} must be an integer, not a boolean.")
        if isinstance(data, int):
            val = data
        elif isinstance(data, str) and data.strip().lstrip("-").isdigit():
            val = int(data.strip())
        else:
            raise serializers.ValidationError(f"{self.label_name} must be a valid integer.")
        return _validate_strict_int(val, self.label_name, self.min_val, self.max_val)


class QuestionAdminSerializer(serializers.ModelSerializer):
    """
    Full Question Bank serializer restricted exclusively to Administrators.
    Includes official answer key (correct_option) and regulatory explanation.
    """

    quiz = serializers.PrimaryKeyRelatedField(
        queryset=Quiz.objects.all(),
        required=False,
    )
    options = serializers.JSONField()
    correct_option = StrictIntField("Correct option", min_val=0, max_val=3)
    order = StrictIntField("Order", min_val=0, required=False, default=0)

    class Meta:
        model = Question
        fields = [
            "id",
            "quiz",
            "text",
            "options",
            "correct_option",
            "explanation",
            "order",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_text(self, value):
        if not value or not str(value).strip():
            raise serializers.ValidationError("Question text cannot be blank.")
        return str(value).strip()

    def validate_options(self, value):
        return _validate_mcq_options(value)

    def validate(self, attrs):
        if not self.instance and "quiz" not in attrs and "quiz" not in self.context:
            raise serializers.ValidationError({"quiz": ["This field is required."]})
        return attrs


class NestedQuestionInputSerializer(serializers.Serializer):
    """Inline MCQ input serializer for bulk quiz authoring by Administrators."""

    text = serializers.CharField(allow_blank=False)
    options = serializers.JSONField()
    correct_option = StrictIntField("Correct option", min_val=0, max_val=3)
    explanation = serializers.CharField(required=False, allow_blank=True, default="")
    order = StrictIntField("Order", min_val=0, required=False, default=0)
    is_active = serializers.BooleanField(required=False, default=True)

    def validate_text(self, value):
        if not value or not value.strip():
            raise serializers.ValidationError("Question text cannot be blank.")
        return value.strip()

    def validate_options(self, value):
        return _validate_mcq_options(value)


class SanitizedQuestionSerializer(serializers.Serializer):
    """
    Anti-cheat serializer for active candidate ExamSessions (REQ-SEC-004).
    Strictly exposes ONLY id, text, and options — answer keys and explanations are sealed.
    """

    id = serializers.CharField(read_only=True)
    text = serializers.CharField(read_only=True)
    options = serializers.ListField(child=serializers.CharField(), read_only=True)


class QuizListSerializer(serializers.ModelSerializer):
    """
    Safe Quiz catalog representation for both Students and Administrators.
    Never exposes raw question bank items or answer keys.
    """

    subject_code = serializers.CharField(source="subject.code", read_only=True)
    subject_title = serializers.CharField(source="subject.title", read_only=True)
    bank_questions_count = serializers.SerializerMethodField(read_only=True)
    effective_question_count = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = Quiz
        fields = [
            "id",
            "subject",
            "subject_code",
            "subject_title",
            "title",
            "description",
            "time_limit_minutes",
            "passing_score",
            "question_count",
            "bank_questions_count",
            "effective_question_count",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_bank_questions_count(self, obj) -> int:
        if hasattr(obj, "active_questions_count"):
            return obj.active_questions_count
        return obj.questions.filter(is_active=True).count()

    def get_effective_question_count(self, obj) -> int:
        bank_count = self.get_bank_questions_count(obj)
        if bank_count <= 0:
            return 0
        return min(int(obj.question_count or 1), bank_count)


class QuizStudentDetailSerializer(QuizListSerializer):
    """
    Student-facing detail view of a Quiz.
    Identical to QuizListSerializer — strictly withholds question bank items and answer keys.
    """


class QuizAdminDetailSerializer(QuizListSerializer):
    """
    Administrator-facing detail view of a Quiz, including the full Question Bank for authoring.
    """

    questions = QuestionAdminSerializer(many=True, read_only=True)

    class Meta(QuizListSerializer.Meta):
        fields = [
            *QuizListSerializer.Meta.fields,
            "questions",
        ]
        read_only_fields = fields


class QuizCreateUpdateSerializer(serializers.ModelSerializer):
    """
    Administrator validation serializer for creating and updating Quizzes, including
    dynamically editable question_count (N) and optional inline question bank authoring.
    """

    subject = serializers.PrimaryKeyRelatedField(queryset=Subject.objects.all())
    time_limit_minutes = StrictIntField(
        "Time limit (minutes)", min_val=1, max_val=600, required=False, default=15
    )
    passing_score = StrictIntField(
        "Passing score", min_val=1, max_val=100, required=False, default=75
    )
    question_count = StrictIntField(
        "Question count", min_val=1, max_val=500, required=False, default=5
    )
    questions = NestedQuestionInputSerializer(many=True, required=False, write_only=True)

    class Meta:
        model = Quiz
        fields = [
            "id",
            "subject",
            "title",
            "description",
            "time_limit_minutes",
            "passing_score",
            "question_count",
            "is_active",
            "questions",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_title(self, value):
        if not value or not str(value).strip():
            raise serializers.ValidationError("Quiz title cannot be blank.")
        val = str(value).strip()
        if len(val) > 255:
            raise serializers.ValidationError("Quiz title cannot exceed 255 characters.")
        return val

    def create(self, validated_data):
        questions_data = validated_data.pop("questions", None)
        with transaction.atomic():
            quiz = Quiz.objects.create(**validated_data)
            if questions_data:
                Question.objects.bulk_create(
                    [
                        Question(
                            quiz=quiz,
                            text=q["text"],
                            options=q["options"],
                            correct_option=q["correct_option"],
                            explanation=q.get("explanation", ""),
                            order=q.get("order", idx + 1),
                            is_active=q.get("is_active", True),
                        )
                        for idx, q in enumerate(questions_data)
                    ]
                )
        return quiz

    def update(self, instance, validated_data):
        questions_data = validated_data.pop("questions", None)
        with transaction.atomic():
            for attr, val in validated_data.items():
                setattr(instance, attr, val)
            instance.save()

            if questions_data is not None:
                instance.questions.all().delete()
                Question.objects.bulk_create(
                    [
                        Question(
                            quiz=instance,
                            text=q["text"],
                            options=q["options"],
                            correct_option=q["correct_option"],
                            explanation=q.get("explanation", ""),
                            order=q.get("order", idx + 1),
                            is_active=q.get("is_active", True),
                        )
                        for idx, q in enumerate(questions_data)
                    ]
                )
        return instance


class ExamSessionListSerializer(serializers.ModelSerializer):
    """Summary representation of an ExamSession without embedded question payloads."""

    quiz_title = serializers.CharField(source="quiz.title", read_only=True)
    subject = serializers.UUIDField(source="quiz.subject_id", read_only=True)
    subject_code = serializers.CharField(source="quiz.subject.code", read_only=True)
    subject_title = serializers.CharField(source="quiz.subject.title", read_only=True)
    total_questions = serializers.SerializerMethodField(read_only=True)
    remaining_seconds = serializers.IntegerField(read_only=True)
    is_expired = serializers.BooleanField(read_only=True)

    class Meta:
        model = ExamSession
        fields = [
            "id",
            "student",
            "quiz",
            "quiz_title",
            "subject",
            "subject_code",
            "subject_title",
            "time_limit_minutes",
            "passing_score",
            "total_questions",
            "started_at",
            "expires_at",
            "remaining_seconds",
            "is_expired",
            "is_submitted",
            "submitted_at",
        ]
        read_only_fields = fields

    def get_total_questions(self, obj) -> int:
        return len(obj.selected_question_ids or [])


class ExamSessionDetailSerializer(ExamSessionListSerializer):
    """
    Active ExamSession payload served to the candidate upon session start or reload.
    Contains sanitized questions ONLY (zero answer keys, zero explanations).
    """

    questions = serializers.SerializerMethodField(read_only=True)

    class Meta(ExamSessionListSerializer.Meta):
        fields = [
            *ExamSessionListSerializer.Meta.fields,
            "draft_answers",
            "questions",
        ]
        read_only_fields = fields

    def get_questions(self, obj):
        sanitized = QuizEngineService.get_sanitized_questions(obj)
        return SanitizedQuestionSerializer(sanitized, many=True).data


class SessionAnswersInputSerializer(serializers.Serializer):
    """Validates top-level structure for save-progress and submit endpoints."""

    answers = serializers.JSONField(required=False, allow_null=True, default=dict)


class QuizAttemptListSerializer(serializers.ModelSerializer):
    """
    Audit ledger row serializer for completed QuizAttempts.
    Used on GET /api/v1/assessments/attempts/ for Admins (all) and Students (own).
    """

    student_name = serializers.CharField(source="student.full_name", read_only=True)
    student_email = serializers.EmailField(source="student.email", read_only=True)
    subject = serializers.UUIDField(source="quiz.subject_id", read_only=True)
    subject_code = serializers.CharField(source="quiz.subject.code", read_only=True)
    subject_title = serializers.CharField(source="quiz.subject.title", read_only=True)
    quiz_title = serializers.CharField(source="quiz.title", read_only=True)
    confetti = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = QuizAttempt
        fields = [
            "id",
            "student",
            "student_name",
            "student_email",
            "subject",
            "subject_code",
            "subject_title",
            "quiz",
            "quiz_title",
            "session",
            "score_percent",
            "passing_score",
            "total_questions",
            "correct_answers",
            "passed",
            "confetti",
            "time_spent_seconds",
            "created_at",
        ]
        read_only_fields = fields

    def get_confetti(self, obj) -> bool:
        return bool(obj.passed)


class QuizAttemptDetailSerializer(QuizAttemptListSerializer):
    """
    Full breakdown serializer for completed QuizAttempts, exposing item-by-item
    question text, options, student selection, official answer key, and EASA rationale.
    Returned ONLY after submission (POST /sessions/{id}/submit/ and GET /attempts/{id}/).
    """

    class Meta(QuizAttemptListSerializer.Meta):
        fields = [
            *QuizAttemptListSerializer.Meta.fields,
            "answers_breakdown",
        ]
        read_only_fields = fields
