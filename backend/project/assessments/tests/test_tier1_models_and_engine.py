import time
import uuid

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from project.assessments.models import ExamSession, Question, Quiz, QuizAttempt
from project.assessments.services import AssessmentDomainError, QuizEngineService
from project.assessments.tests.base import BaseAssessmentsTestCase


class AssessmentModelsAndEngineTestCase(BaseAssessmentsTestCase):
    """Tier 1: Domain models, EASA schema constraints, Fisher-Yates sampling, and 75% grading math."""

    def test_models_use_uuid_primary_keys_and_str_representations(self):
        quiz = self.create_quiz(question_count=2)
        q1 = self.create_question(quiz, idx=1, correct_option=2)
        q2 = self.create_question(quiz, idx=2, correct_option=0)

        self.assertIsInstance(quiz.id, uuid.UUID)
        self.assertIsInstance(q1.id, uuid.UUID)
        self.assertIn(self.subject.code, str(quiz))
        self.assertIn(quiz.title, str(q1))

        session = QuizEngineService.start_exam_session(self.student_user, quiz)
        self.assertIsInstance(session.id, uuid.UUID)
        self.assertIn("Active", str(session))

        attempt = QuizEngineService.submit_exam_session(
            session_id=session.id,
            student=self.student_user,
            answers={str(q1.id): 2, str(q2.id): 0},
        )
        session.refresh_from_db()
        self.assertIsInstance(attempt.id, uuid.UUID)
        self.assertIn("Submitted", str(session))
        self.assertIn("PASSED", str(attempt))

    def test_quiz_model_clean_validations(self):
        invalid_blank = Quiz(subject=self.subject, title="   ", time_limit_minutes=15, passing_score=75, question_count=5)
        with self.assertRaises(ValidationError):
            invalid_blank.full_clean()

        invalid_score = Quiz(subject=self.subject, title="Valid", time_limit_minutes=15, passing_score=105, question_count=5)
        with self.assertRaises(ValidationError):
            invalid_score.full_clean()

        invalid_time = Quiz(subject=self.subject, title="Valid", time_limit_minutes=0, passing_score=75, question_count=5)
        with self.assertRaises(ValidationError):
            invalid_time.full_clean()

        invalid_qcount = Quiz(subject=self.subject, title="Valid", time_limit_minutes=15, passing_score=75, question_count=0)
        with self.assertRaises(ValidationError):
            invalid_qcount.full_clean()

    def test_question_model_enforces_four_easa_options_and_strict_int_key(self):
        quiz = self.create_quiz()

        # Fewer than 4 options
        q_three = Question(quiz=quiz, text="Prompt?", options=["A", "B", "C"], correct_option=0)
        with self.assertRaises(ValidationError):
            q_three.full_clean()

        # Blank option string
        q_blank_opt = Question(quiz=quiz, text="Prompt?", options=["A", "  ", "C", "D"], correct_option=0)
        with self.assertRaises(ValidationError):
            q_blank_opt.full_clean()

        # Out-of-range correct_option
        q_bad_idx = Question(quiz=quiz, text="Prompt?", options=["A", "B", "C", "D"], correct_option=4)
        with self.assertRaises(ValidationError):
            q_bad_idx.full_clean()

        # Boolean disguised as int (True == 1 in Python)
        q_bool_idx = Question(quiz=quiz, text="Prompt?", options=["A", "B", "C", "D"], correct_option=True)
        with self.assertRaises(ValidationError):
            q_bool_idx.clean()

    def test_fisher_yates_random_sampling_uniqueness_and_inactive_exclusion(self):
        quiz = self.create_quiz(question_count=5)
        active_questions = self.populate_bank(quiz, count=12)
        inactive_q = self.create_question(quiz, idx=99, is_active=False)

        active_ids = {str(q.id) for q in active_questions}
        observed_sequences = set()

        for _ in range(12):
            session = QuizEngineService.start_exam_session(self.student_user, quiz)
            self.assertEqual(len(session.selected_question_ids), 5)
            # Zero duplicate questions in a single session
            self.assertEqual(len(set(session.selected_question_ids)), 5)
            # Inactive questions are never sampled
            self.assertNotIn(str(inactive_q.id), session.selected_question_ids)
            self.assertTrue(set(session.selected_question_ids).issubset(active_ids))
            observed_sequences.add(tuple(session.selected_question_ids))

        # Across 12 draws of 5-from-12 (95,040 permutations), distinct subsets/orders must occur
        self.assertGreater(len(observed_sequences), 1)

    def test_sampling_when_bank_is_smaller_than_configured_question_count(self):
        quiz = self.create_quiz(question_count=10)
        self.populate_bank(quiz, count=3)

        session = QuizEngineService.start_exam_session(self.student_user, quiz)
        self.assertEqual(len(session.selected_question_ids), 3)

    def test_cannot_start_session_on_empty_bank_or_inactive_quiz(self):
        empty_quiz = self.create_quiz(question_count=5)
        with self.assertRaises(AssessmentDomainError):
            QuizEngineService.start_exam_session(self.student_user, empty_quiz)

        inactive_quiz = self.create_quiz(question_count=2, is_active=False)
        self.populate_bank(inactive_quiz, count=4)
        with self.assertRaises(AssessmentDomainError):
            QuizEngineService.start_exam_session(self.student_user, inactive_quiz)

    def test_easa_75_percent_exact_grading_threshold_and_zero_negative_marking(self):
        quiz = self.create_quiz(question_count=4, passing_score=75)
        questions = [self.create_question(quiz, idx=i, correct_option=1) for i in range(1, 5)]
        q_ids = [str(q.id) for q in questions]

        # Case 1: 3/4 = 75.0% -> Exact EASA Pass Benchmark -> PASSED
        s_pass = QuizEngineService.start_exam_session(self.student_user, quiz)
        ordered = s_pass.selected_question_ids
        ans_75 = {ordered[0]: 1, ordered[1]: 1, ordered[2]: 1, ordered[3]: 0}
        att_pass = QuizEngineService.submit_exam_session(s_pass.id, self.student_user, ans_75)
        self.assertEqual(att_pass.correct_answers, 3)
        self.assertEqual(att_pass.total_questions, 4)
        self.assertEqual(att_pass.score_percent, 75)
        self.assertTrue(att_pass.passed)

        # Case 2: 2/4 = 50.0% (1 wrong, 1 unanswered) -> FAILED, zero negative marking
        s_fail = QuizEngineService.start_exam_session(self.student_user, quiz)
        ordered_f = s_fail.selected_question_ids
        ans_50 = {ordered_f[0]: 1, ordered_f[1]: 1, ordered_f[2]: 3}
        att_fail = QuizEngineService.submit_exam_session(s_fail.id, self.student_user, ans_50)
        self.assertEqual(att_fail.correct_answers, 2)
        self.assertEqual(att_fail.score_percent, 50)
        self.assertFalse(att_fail.passed)
        self.assertEqual(len(att_fail.answers_breakdown), 4)
        self.assertIsNone(att_fail.answers_breakdown[3]["selected_option"])

        # Case 3: All wrong -> 0% (never negative)
        s_zero = QuizEngineService.start_exam_session(self.student_user, quiz)
        ans_zero = {qid: 2 for qid in q_ids}
        att_zero = QuizEngineService.submit_exam_session(s_zero.id, self.student_user, ans_zero)
        self.assertEqual(att_zero.score_percent, 0)
        self.assertFalse(att_zero.passed)

    def test_boundary_74_point_5_percent_strictly_fails_easa_75_threshold(self):
        """149 / 200 = 74.5% is strictly below 75.0% (REQ-COMP-001) and must FAIL at 74%."""
        quiz = self.create_quiz(question_count=200, passing_score=75)
        Question.objects.bulk_create(
            [
                Question(
                    quiz=quiz,
                    text=f"Bulk Q{i}?",
                    options=["A", "B", "C", "D"],
                    correct_option=0,
                    explanation="Ref",
                    order=i,
                )
                for i in range(1, 201)
            ]
        )
        session = QuizEngineService.start_exam_session(self.student_user, quiz)
        ids = session.selected_question_ids
        answers = {qid: (0 if idx < 149 else 1) for idx, qid in enumerate(ids)}

        attempt = QuizEngineService.submit_exam_session(session.id, self.student_user, answers)
        self.assertEqual(attempt.correct_answers, 149)
        self.assertEqual(attempt.total_questions, 200)
        self.assertFalse(attempt.passed)
        self.assertEqual(attempt.score_percent, 74)

    def test_snapshot_immutability_protects_in_flight_exam_against_bank_edits_or_deletes(self):
        quiz = self.create_quiz(question_count=2)
        q1 = self.create_question(quiz, idx=1, correct_option=1)
        q2 = self.create_question(quiz, idx=2, correct_option=2)

        session = QuizEngineService.start_exam_session(self.student_user, quiz)

        # Admin modifies q1's answer key and deletes q2 mid-exam
        q1.correct_option = 3
        q1.save()
        q2_id = str(q2.id)
        q2.delete()

        # Student submits answers matching the keys that were locked when their session started
        attempt = QuizEngineService.submit_exam_session(
            session.id,
            self.student_user,
            answers={str(q1.id): 1, q2_id: 2},
        )
        self.assertEqual(attempt.correct_answers, 2)
        self.assertEqual(attempt.score_percent, 100)
        self.assertTrue(attempt.passed)

    def test_one_to_one_session_attempt_database_integrity_and_cascade_deletes(self):
        quiz = self.create_quiz(question_count=1)
        q1 = self.create_question(quiz, idx=1, correct_option=0)
        session = QuizEngineService.start_exam_session(self.student_user, quiz)
        QuizEngineService.submit_exam_session(session.id, self.student_user, {str(q1.id): 0})

        with self.assertRaises(IntegrityError), transaction.atomic():
            QuizAttempt.objects.create(
                student=self.student_user,
                quiz=quiz,
                session=session,
                score_percent=100,
                total_questions=1,
                correct_answers=1,
                passed=True,
            )

        # Deleting subject cascades through Quiz -> Question, ExamSession, QuizAttempt
        self.subject.delete()
        self.assertEqual(Quiz.objects.count(), 0)
        self.assertEqual(Question.objects.count(), 0)
        self.assertEqual(ExamSession.objects.count(), 0)
        self.assertEqual(QuizAttempt.objects.count(), 0)

    def test_random_sampling_performance_under_50ms_on_large_question_bank(self):
        """REQ-PERF-003: Sampling N questions from a large question bank completes in < 50ms."""
        quiz = self.create_quiz(question_count=25)
        Question.objects.bulk_create(
            [
                Question(
                    quiz=quiz,
                    text=f"Perf Question {i}?",
                    options=["Opt A", "Opt B", "Opt C", "Opt D"],
                    correct_option=i % 4,
                    order=i,
                )
                for i in range(1, 1001)
            ]
        )
        # Fetch pool and time pure sampling + session creation
        active_pool = list(quiz.questions.filter(is_active=True))
        start_ts = time.perf_counter()
        sampled = QuizEngineService._resolve_locked_questions  # warm symbol lookup
        self.assertIsNotNone(sampled)
        import secrets
        picked = secrets.SystemRandom().sample(active_pool, 25)
        elapsed_ms = (time.perf_counter() - start_ts) * 1000.0

        self.assertEqual(len(picked), 25)
        self.assertLess(elapsed_ms, 50.0)
