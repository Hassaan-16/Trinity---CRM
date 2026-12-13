from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from project.core.models import BaseModel


class Quiz(BaseModel):
    """
    Assessment configuration attached to an EASA curriculum Subject (Course or Module).
    Supports a dynamically editable question_count (N) drawn randomly per student attempt
    and defaults to the statutory 75% EASA Part-66 Appendix II passing threshold.
    """

    subject = models.ForeignKey(
        "curriculum.Subject",
        on_delete=models.CASCADE,
        related_name="quizzes",
    )
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    time_limit_minutes = models.PositiveIntegerField(default=15)
    passing_score = models.PositiveIntegerField(default=75)
    question_count = models.PositiveIntegerField(default=5)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["created_at"]
        verbose_name = "Quiz"
        verbose_name_plural = "Quizzes"

    def clean(self):
        errors = {}
        if not self.title or not str(self.title).strip():
            errors["title"] = "Quiz title cannot be blank."
        if self.time_limit_minutes is None or self.time_limit_minutes < 1:
            errors["time_limit_minutes"] = "Time limit must be at least 1 minute."
        if self.passing_score is None or not (1 <= self.passing_score <= 100):
            errors["passing_score"] = "Passing score must be between 1 and 100."
        if self.question_count is None or self.question_count < 1:
            errors["question_count"] = "Question count must be at least 1."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.subject.code} - {self.title}"


class Question(BaseModel):
    """
    Multiple-Choice Question (MCQ) in a Quiz's master Question Bank.
    Complies with EASA Part-66 Appendix II: 4 options [A, B, C, D] and 1 correct option (0..3).
    """

    quiz = models.ForeignKey(
        Quiz,
        on_delete=models.CASCADE,
        related_name="questions",
    )
    text = models.TextField()
    options = models.JSONField(default=list)
    correct_option = models.PositiveSmallIntegerField()
    explanation = models.TextField(blank=True, default="")
    order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ["order", "created_at"]
        verbose_name = "Question"
        verbose_name_plural = "Questions"

    def clean(self):
        errors = {}
        if not self.text or not str(self.text).strip():
            errors["text"] = "Question text cannot be blank."

        if not isinstance(self.options, list) or len(self.options) != 4:
            errors["options"] = "Question must define a list of exactly 4 options (A, B, C, D)."
        elif any(not isinstance(opt, str) or not opt.strip() for opt in self.options):
            errors["options"] = "All 4 answer options must be non-empty strings."

        if (
            isinstance(self.correct_option, bool)
            or not isinstance(self.correct_option, int)
            or not (0 <= self.correct_option <= 3)
        ):
            errors["correct_option"] = "Correct option index must be an integer between 0 and 3."

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        snippet = (self.text or "")[:60]
        return f"[{self.quiz.title}] {snippet}"


class ExamSession(BaseModel):
    """
    Active or completed timed examination session for a candidate.
    Locks the randomly sampled question IDs and immutable question snapshots at session start.
    Answer keys in question_snapshots are strictly server-encapsulated until submission.
    """

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="exam_sessions",
    )
    quiz = models.ForeignKey(
        Quiz,
        on_delete=models.CASCADE,
        related_name="sessions",
    )
    selected_question_ids = models.JSONField(default=list)
    question_snapshots = models.JSONField(default=list)
    draft_answers = models.JSONField(default=dict, blank=True)
    time_limit_minutes = models.PositiveIntegerField(default=15)
    passing_score = models.PositiveIntegerField(default=75)
    started_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField()
    submitted_at = models.DateTimeField(null=True, blank=True)
    is_submitted = models.BooleanField(default=False, db_index=True)

    class Meta:
        ordering = ["-started_at", "-created_at"]
        verbose_name = "Exam Session"
        verbose_name_plural = "Exam Sessions"

    def save(self, *args, **kwargs):
        if not self.started_at:
            self.started_at = timezone.now()
        if not self.expires_at:
            self.expires_at = self.started_at + timedelta(minutes=self.time_limit_minutes or 15)
        super().save(*args, **kwargs)

    @property
    def is_expired(self) -> bool:
        return not self.is_submitted and timezone.now() > self.expires_at

    @property
    def remaining_seconds(self) -> int:
        if self.is_submitted:
            return 0
        delta = int((self.expires_at - timezone.now()).total_seconds())
        return max(0, delta)

    def __str__(self):
        state = "Submitted" if self.is_submitted else "Active"
        return f"{self.student.email} - {self.quiz.title} ({state})"


class QuizAttempt(BaseModel):
    """
    Immutable audit record generated when an ExamSession is submitted and graded.
    Powers student post-exam feedback and the administrator Quiz Attempts audit ledger.
    """

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="quiz_attempts",
    )
    quiz = models.ForeignKey(
        Quiz,
        on_delete=models.CASCADE,
        related_name="attempts",
    )
    session = models.OneToOneField(
        ExamSession,
        on_delete=models.CASCADE,
        related_name="attempt",
    )
    score_percent = models.PositiveIntegerField()
    passing_score = models.PositiveIntegerField(default=75)
    total_questions = models.PositiveIntegerField()
    correct_answers = models.PositiveIntegerField()
    passed = models.BooleanField(db_index=True)
    time_spent_seconds = models.PositiveIntegerField(default=0)
    answers_breakdown = models.JSONField(default=list)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Quiz Attempt"
        verbose_name_plural = "Quiz Attempts"

    def __str__(self):
        outcome = "PASSED" if self.passed else "FAILED"
        return f"{self.student.email} - {self.quiz.title} ({self.score_percent}% {outcome})"
