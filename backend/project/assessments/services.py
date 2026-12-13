import secrets
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction
from django.utils import timezone

from project.assessments.models import ExamSession, Question, Quiz, QuizAttempt

# Network latency buffer allowing legitimate client auto-submissions when the countdown hits 00:00
TIMED_SUBMISSION_GRACE_SECONDS = 30

_SYSTEM_RNG = secrets.SystemRandom()


class AssessmentDomainError(Exception):
    """Domain validation or state-transition violation in the assessment engine."""


class AssessmentPermissionError(Exception):
    """Raised when a user attempts to mutate or submit another candidate's exam session."""


class QuizEngineService:
    """
    Core examination service implementing:
    - Cryptographically secure Fisher-Yates random question sampling (N <= M)
    - Server-side answer key concealment on active ExamSessions
    - Timed ExamSession lifecycle, draft progress auto-save, and replay prevention
    - Exact EASA Part-66 Appendix II grading (75.0% benchmark, zero negative marking)
    - Immutable QuizAttempt audit breakdown generation
    """

    @staticmethod
    def start_exam_session(student, quiz: Quiz) -> ExamSession:
        if not student or not getattr(student, "is_authenticated", False):
            raise AssessmentPermissionError("Authentication is required to start an exam session.")
        if not getattr(student, "is_active", True):
            raise AssessmentPermissionError("Inactive user accounts cannot start an exam session.")
        if not quiz.is_active:
            raise AssessmentDomainError("This quiz is currently inactive and unavailable for attempts.")

        active_bank = list(quiz.questions.filter(is_active=True))
        if not active_bank:
            raise AssessmentDomainError(
                "Cannot start quiz: no active questions exist in the question bank."
            )

        configured_count = max(1, int(quiz.question_count or 1))
        sample_size = min(configured_count, len(active_bank))

        # Cryptographically secure partial Fisher-Yates shuffle without replacement
        sampled_questions = _SYSTEM_RNG.sample(active_bank, sample_size)

        selected_ids = [str(q.id) for q in sampled_questions]
        snapshots = [
            {
                "id": str(q.id),
                "text": q.text,
                "options": list(q.options),
                "correct_option": int(q.correct_option),
                "explanation": q.explanation or "",
            }
            for q in sampled_questions
        ]

        now = timezone.now()
        time_limit = max(1, int(quiz.time_limit_minutes or 15))
        passing_score = int(quiz.passing_score if quiz.passing_score is not None else 75)

        return ExamSession.objects.create(
            student=student,
            quiz=quiz,
            selected_question_ids=selected_ids,
            question_snapshots=snapshots,
            draft_answers={},
            time_limit_minutes=time_limit,
            passing_score=passing_score,
            started_at=now,
            expires_at=now + timedelta(minutes=time_limit),
            is_submitted=False,
        )

    @staticmethod
    def _resolve_locked_questions(session: ExamSession) -> list[dict]:
        """
        Return the ordered list of locked question records (including official keys) for
        server-side grading. Prefers immutable session.question_snapshots and falls back
        to database lookup in selected_question_ids order for manually constructed sessions.
        """
        if session.question_snapshots and isinstance(session.question_snapshots, list):
            return session.question_snapshots

        ordered_ids = [str(qid) for qid in (session.selected_question_ids or [])]
        if not ordered_ids:
            return []

        db_questions = {
            str(q.id): q for q in Question.objects.filter(id__in=ordered_ids)
        }
        resolved = []
        for qid in ordered_ids:
            q_obj = db_questions.get(qid)
            if q_obj is not None:
                resolved.append(
                    {
                        "id": str(q_obj.id),
                        "text": q_obj.text,
                        "options": list(q_obj.options),
                        "correct_option": int(q_obj.correct_option),
                        "explanation": q_obj.explanation or "",
                    }
                )
        return resolved

    @classmethod
    def get_sanitized_questions(cls, session: ExamSession) -> list[dict]:
        """
        Return locked session questions STRICTLY stripped of correct_option and explanation.
        Safe for transmission to students during active assessments (REQ-SEC-004).
        """
        locked = cls._resolve_locked_questions(session)
        return [
            {
                "id": str(item["id"]),
                "text": item["text"],
                "options": list(item["options"]),
            }
            for item in locked
        ]

    @staticmethod
    def validate_answers_payload(session: ExamSession, answers) -> dict[str, int | None]:
        if answers is None:
            return {}
        if not isinstance(answers, dict):
            raise AssessmentDomainError(
                "Answers payload must be a JSON object mapping question IDs to option indices (0-3)."
            )

        allowed_ids = {str(qid) for qid in (session.selected_question_ids or [])}
        normalized: dict[str, int | None] = {}

        for raw_qid, raw_choice in answers.items():
            qid = str(raw_qid)
            if qid not in allowed_ids:
                raise AssessmentDomainError(
                    f"Submitted question '{qid}' does not belong to this examination session."
                )

            if raw_choice is None:
                normalized[qid] = None
            elif (
                isinstance(raw_choice, bool)
                or not isinstance(raw_choice, int)
                or not (0 <= raw_choice <= 3)
            ):
                raise AssessmentDomainError(
                    f"Invalid option index for question '{qid}'. Must be an integer 0, 1, 2, 3, or null."
                )
            else:
                normalized[qid] = raw_choice

        return normalized

    @classmethod
    def save_draft_progress(
        cls,
        session_id,
        student,
        answers,
        grace_seconds: int = TIMED_SUBMISSION_GRACE_SECONDS,
    ) -> ExamSession:
        with transaction.atomic():
            session = (
                ExamSession.objects.select_for_update()
                .select_related("quiz", "quiz__subject", "student")
                .get(pk=session_id)
            )

            if session.student_id != student.id:
                raise AssessmentPermissionError(
                    "You do not have permission to modify another student's examination session."
                )
            if session.is_submitted:
                raise AssessmentDomainError(
                    "Cannot update progress: this examination session has already been submitted."
                )

            now = timezone.now()
            if now > session.expires_at + timedelta(seconds=grace_seconds):
                raise AssessmentDomainError(
                    "Cannot update progress: examination session time limit has expired."
                )

            validated = cls.validate_answers_payload(session, answers)
            merged = dict(session.draft_answers or {})
            for qid, choice in validated.items():
                if choice is None:
                    merged.pop(qid, None)
                else:
                    merged[qid] = choice

            session.draft_answers = merged
            session.save(update_fields=["draft_answers", "updated_at"])
            return session

    @classmethod
    def submit_exam_session(
        cls,
        session_id,
        student,
        answers=None,
        grace_seconds: int = TIMED_SUBMISSION_GRACE_SECONDS,
    ) -> QuizAttempt:
        with transaction.atomic():
            session = (
                ExamSession.objects.select_for_update()
                .select_related("quiz", "quiz__subject", "student")
                .get(pk=session_id)
            )

            if session.student_id != student.id:
                raise AssessmentPermissionError(
                    "You do not have permission to submit another student's examination session."
                )

            if session.is_submitted:
                raise AssessmentDomainError(
                    "This examination session has already been submitted."
                )

            now = timezone.now()
            if now > session.expires_at + timedelta(seconds=grace_seconds):
                raise AssessmentDomainError(
                    "Examination session time limit has expired."
                )

            locked_questions = cls._resolve_locked_questions(session)
            total_questions = len(locked_questions)
            if total_questions == 0:
                raise AssessmentDomainError(
                    "Examination session contains zero locked questions and cannot be graded."
                )

            draft_validated = cls.validate_answers_payload(session, session.draft_answers or {})
            incoming_validated = cls.validate_answers_payload(session, answers)

            effective_answers = dict(draft_validated)
            if answers is not None:
                effective_answers.update(incoming_validated)

            correct_answers = 0
            breakdown = []

            for item in locked_questions:
                qid = str(item["id"])
                correct_opt = int(item["correct_option"])
                selected_opt = effective_answers.get(qid, None)
                is_correct = selected_opt is not None and selected_opt == correct_opt
                if is_correct:
                    correct_answers += 1

                breakdown.append(
                    {
                        "question_id": qid,
                        "question_text": item["text"],
                        "options": list(item["options"]),
                        "selected_option": selected_opt,
                        "correct_option": correct_opt,
                        "is_correct": is_correct,
                        "explanation": item.get("explanation", "") or "",
                    }
                )

            passing_threshold = int(
                session.passing_score
                if session.passing_score is not None
                else (session.quiz.passing_score or 75)
            )

            # Exact rational threshold check: e.g. 74.5% (149/200) is strictly < 75.0% -> FAILED
            passed = (correct_answers * 100) >= (passing_threshold * total_questions)

            exact_pct = (Decimal(correct_answers) * Decimal(100)) / Decimal(total_questions)
            rounded_pct = int(exact_pct.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
            if not passed and rounded_pct >= passing_threshold:
                score_percent = max(0, passing_threshold - 1)
            else:
                score_percent = rounded_pct

            elapsed_seconds = int(round((now - session.started_at).total_seconds()))
            max_seconds = max(1, int(session.time_limit_minutes or 15)) * 60
            time_spent_seconds = max(0, min(elapsed_seconds, max_seconds))

            session.is_submitted = True
            session.submitted_at = now
            session.draft_answers = {
                k: v for k, v in effective_answers.items() if v is not None
            }
            session.save(update_fields=["is_submitted", "submitted_at", "draft_answers", "updated_at"])

            attempt = QuizAttempt.objects.create(
                student=student,
                quiz=session.quiz,
                session=session,
                score_percent=score_percent,
                passing_score=passing_threshold,
                total_questions=total_questions,
                correct_answers=correct_answers,
                passed=passed,
                time_spent_seconds=time_spent_seconds,
                answers_breakdown=breakdown,
            )
            return attempt
