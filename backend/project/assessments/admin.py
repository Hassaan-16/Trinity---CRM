from django.contrib import admin

from project.assessments.models import ExamSession, Question, Quiz, QuizAttempt


class QuestionInline(admin.TabularInline):
    model = Question
    extra = 0
    fields = ["order", "text", "options", "correct_option", "explanation", "is_active"]


@admin.register(Quiz)
class QuizAdmin(admin.ModelAdmin):
    inlines = [QuestionInline]
    list_display = [
        "title",
        "subject",
        "question_count",
        "time_limit_minutes",
        "passing_score",
        "is_active",
        "created_at",
    ]
    list_filter = ["is_active", "subject__category", "created_at"]
    search_fields = ["title", "description", "subject__code", "subject__title"]
    ordering = ["created_at"]


@admin.register(Question)
class QuestionAdmin(admin.ModelAdmin):
    list_display = ["order", "short_text", "quiz", "correct_option", "is_active", "created_at"]
    list_filter = ["is_active", "quiz__subject__category", "quiz"]
    search_fields = ["text", "explanation", "quiz__title", "quiz__subject__code"]
    ordering = ["quiz", "order", "created_at"]

    @admin.display(description="Question Prompt")
    def short_text(self, obj):
        text = obj.text or ""
        return f"{text[:75]}..." if len(text) > 75 else text


@admin.register(ExamSession)
class ExamSessionAdmin(admin.ModelAdmin):
    list_display = [
        "student",
        "quiz",
        "is_submitted",
        "time_limit_minutes",
        "passing_score",
        "started_at",
        "expires_at",
        "submitted_at",
    ]
    list_filter = ["is_submitted", "started_at"]
    search_fields = ["student__email", "student__full_name", "quiz__title", "quiz__subject__code"]
    readonly_fields = [
        "selected_question_ids",
        "question_snapshots",
        "started_at",
        "expires_at",
        "submitted_at",
        "created_at",
        "updated_at",
    ]
    ordering = ["-started_at"]


@admin.register(QuizAttempt)
class QuizAttemptAdmin(admin.ModelAdmin):
    """Immutable administrative audit ledger for completed examination attempts."""

    list_display = [
        "student",
        "quiz",
        "score_percent",
        "passing_score",
        "correct_answers",
        "total_questions",
        "passed",
        "time_spent_seconds",
        "created_at",
    ]
    list_filter = ["passed", "quiz__subject__category", "created_at"]
    search_fields = [
        "student__email",
        "student__full_name",
        "quiz__title",
        "quiz__subject__code",
        "quiz__subject__title",
    ]
    readonly_fields = [
        "student",
        "quiz",
        "session",
        "score_percent",
        "passing_score",
        "total_questions",
        "correct_answers",
        "passed",
        "time_spent_seconds",
        "answers_breakdown",
        "created_at",
        "updated_at",
    ]
    ordering = ["-created_at"]

    def has_add_permission(self, request):
        return False
