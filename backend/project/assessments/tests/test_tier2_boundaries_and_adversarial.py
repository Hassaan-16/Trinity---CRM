from datetime import timedelta

from django.utils import timezone
from rest_framework import status

from project.assessments.models import ExamSession, Question, QuizAttempt
from project.assessments.tests.base import BaseAssessmentsTestCase


class AssessmentBoundariesAndAdversarialTestCase(BaseAssessmentsTestCase):
    """Tier 2 & Tier 5: Timer expiry, replay prevention, answer-stuffing, dynamic question_count, and malformed inputs."""

    def setUp(self):
        super().setUp()
        self.quiz = self.create_quiz(question_count=3, time_limit_minutes=15, passing_score=75)
        self.bank = self.populate_bank(self.quiz, count=6)

    def test_timer_grace_window_allows_00_00_autosubmit_but_blocks_overdue_sessions(self):
        self.client.force_authenticate(user=self.student_user)

        # 1. Submission arriving 10s past 15m limit (within 30s auto-submit network grace) succeeds
        s1_res = self.client.post(f"{self.quizzes_url}{self.quiz.id}/start/")
        s1 = ExamSession.objects.get(pk=s1_res.json()["id"])
        now = timezone.now()
        s1.started_at = now - timedelta(minutes=15, seconds=10)
        s1.expires_at = s1.started_at + timedelta(minutes=15)
        s1.save()

        sub1 = self.client.post(f"{self.sessions_url}{s1.id}/submit/", {}, format="json")
        self.assertEqual(sub1.status_code, status.HTTP_200_OK)
        # Elapsed time is clamped to quiz limit (15 * 60 = 900s)
        self.assertEqual(sub1.json()["time_spent_seconds"], 900)

        # 2. Submission arriving 2 minutes past 15m limit (beyond 30s grace) is rejected with 400
        s2_res = self.client.post(f"{self.quizzes_url}{self.quiz.id}/start/")
        s2 = ExamSession.objects.get(pk=s2_res.json()["id"])
        s2.started_at = now - timedelta(minutes=17)
        s2.expires_at = s2.started_at + timedelta(minutes=15)
        s2.save()

        prog2 = self.client.patch(
            f"{self.sessions_url}{s2.id}/save-progress/",
            {"answers": {}},
            format="json",
        )
        self.assertEqual(prog2.status_code, status.HTTP_400_BAD_REQUEST)

        sub2 = self.client.post(f"{self.sessions_url}{s2.id}/submit/", {}, format="json")
        self.assertEqual(sub2.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("expired", sub2.json()["detail"].lower())
        self.assertEqual(QuizAttempt.objects.filter(session=s2).count(), 0)

    def test_replay_double_submission_rejected_and_preserves_single_attempt(self):
        self.client.force_authenticate(user=self.student_user)
        session_data = self.client.post(f"{self.quizzes_url}{self.quiz.id}/start/").json()
        session_id = session_data["id"]

        first_submit = self.client.post(f"{self.sessions_url}{session_id}/submit/", {}, format="json")
        self.assertEqual(first_submit.status_code, status.HTTP_200_OK)

        second_submit = self.client.post(f"{self.sessions_url}{session_id}/submit/", {}, format="json")
        self.assertEqual(second_submit.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("already been submitted", second_submit.json()["detail"].lower())

        late_progress = self.client.patch(
            f"{self.sessions_url}{session_id}/save-progress/",
            {"answers": {}},
            format="json",
        )
        self.assertEqual(late_progress.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(QuizAttempt.objects.count(), 1)

    def test_answer_stuffing_and_malformed_option_types_rejected_with_400(self):
        self.client.force_authenticate(user=self.student_user)
        session_data = self.client.post(f"{self.quizzes_url}{self.quiz.id}/start/").json()
        session_id = session_data["id"]
        locked_ids = {q["id"] for q in session_data["questions"]}
        valid_qid = session_data["questions"][0]["id"]

        # Find a question in the same quiz's bank that was NOT sampled into this session
        unsampled_q = next(q for q in self.bank if str(q.id) not in locked_ids)

        # 1. Stuffing an unsampled question ID
        stuff_res = self.client.post(
            f"{self.sessions_url}{session_id}/submit/",
            {"answers": {str(unsampled_q.id): 1}},
            format="json",
        )
        self.assertEqual(stuff_res.status_code, status.HTTP_400_BAD_REQUEST)

        # 2. Invalid option payloads: boolean, out-of-range, negative, string, list, non-dict answers
        bad_payloads = [
            {"answers": {valid_qid: True}},
            {"answers": {valid_qid: False}},
            {"answers": {valid_qid: 4}},
            {"answers": {valid_qid: -1}},
            {"answers": {valid_qid: "B"}},
            {"answers": {valid_qid: [1]}},
            {"answers": ["not", "a", "dict"]},
            {"answers": "invalid"},
            [1, 2, 3],
        ]
        for bad in bad_payloads:
            res = self.client.post(
                f"{self.sessions_url}{session_id}/submit/",
                bad,
                format="json",
            )
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, f"Failed to reject {bad}")

    def test_save_progress_refresh_recovery_and_empty_body_submit(self):
        """REQ-REL-002: Saved draft progress survives reload and grades cleanly on empty-body submit."""
        self.client.force_authenticate(user=self.student_user)
        # Create deterministic 2-question quiz where correct_option=2 for all
        quiz = self.create_quiz(question_count=2, passing_score=50)
        q1 = self.create_question(quiz, idx=1, correct_option=2)
        q2 = self.create_question(quiz, idx=2, correct_option=2)

        session_data = self.client.post(f"{self.quizzes_url}{quiz.id}/start/").json()
        sid = session_data["id"]

        # Save q1=2 and q2=0
        self.client.patch(
            f"{self.sessions_url}{sid}/save-progress/",
            {"answers": {str(q1.id): 2, str(q2.id): 0}},
            format="json",
        )
        # Clear q2 by setting null
        self.client.patch(
            f"{self.sessions_url}{sid}/save-progress/",
            {"answers": {str(q2.id): None}},
            format="json",
        )

        # Simulate browser refresh: GET /sessions/{id}/ restores draft_answers
        reload_res = self.client.get(f"{self.sessions_url}{sid}/")
        self.assertEqual(reload_res.status_code, status.HTTP_200_OK)
        self.assertEqual(reload_res.json()["draft_answers"], {str(q1.id): 2})

        # Submit with empty body {} -> grades saved draft_answers (1/2 = 50% -> PASSED)
        sub_res = self.client.post(f"{self.sessions_url}{sid}/submit/", {}, format="json")
        self.assertEqual(sub_res.status_code, status.HTTP_200_OK)
        self.assertEqual(sub_res.json()["correct_answers"], 1)
        self.assertEqual(sub_res.json()["score_percent"], 50)
        self.assertTrue(sub_res.json()["passed"])
        self.assertTrue(sub_res.json()["confetti"])

    def test_dynamic_question_count_editing_and_inline_bulk_quiz_authoring(self):
        self.client.force_authenticate(user=self.admin_user)

        # Admin creates a quiz inline with 5 questions and question_count=2
        bulk_payload = {
            "subject": str(self.subject.id),
            "title": "Inline Authored Avionics Quiz",
            "description": "ARINC 429 & EFIS test",
            "time_limit_minutes": 20,
            "passing_score": 75,
            "question_count": 2,
            "questions": [
                {
                    "text": f"Inline MCQ #{i}?",
                    "options": ["Choice A", "Choice B", "Choice C", "Choice D"],
                    "correct_option": i % 4,
                    "explanation": f"Rationale #{i}",
                }
                for i in range(1, 6)
            ],
        }
        create_res = self.client.post(self.quizzes_url, bulk_payload, format="json")
        self.assertEqual(create_res.status_code, status.HTTP_201_CREATED)
        quiz_id = create_res.json()["id"]
        self.assertEqual(Question.objects.filter(quiz_id=quiz_id).count(), 5)

        # Student starts attempt -> receives 2 questions
        self.client.force_authenticate(user=self.student_user)
        s_first = self.client.post(f"{self.quizzes_url}{quiz_id}/start/")
        self.assertEqual(len(s_first.json()["questions"]), 2)

        # Admin dynamically edits question_count to 4 without resending questions
        self.client.force_authenticate(user=self.admin_user)
        patch_res = self.client.patch(
            f"{self.quizzes_url}{quiz_id}/",
            {"question_count": 4},
            format="json",
        )
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)
        self.assertEqual(Question.objects.filter(quiz_id=quiz_id).count(), 5)

        # Student starts new attempt -> immediately receives 4 questions
        self.client.force_authenticate(user=self.student_user)
        s_second = self.client.post(f"{self.quizzes_url}{quiz_id}/start/")
        self.assertEqual(len(s_second.json()["questions"]), 4)

    def test_serializer_boundary_validations_for_admin_quiz_and_question_authoring(self):
        self.client.force_authenticate(user=self.admin_user)

        # Invalid quiz payloads
        bad_quizzes = [
            {"subject": str(self.subject.id), "title": "   "},
            {"subject": str(self.subject.id), "title": "Bad Time", "time_limit_minutes": 0},
            {"subject": str(self.subject.id), "title": "Bad Time Bool", "time_limit_minutes": True},
            {"subject": str(self.subject.id), "title": "Bad Pass", "passing_score": 0},
            {"subject": str(self.subject.id), "title": "Bad Pass High", "passing_score": 101},
            {"subject": str(self.subject.id), "title": "Bad Count", "question_count": 0},
        ]
        for payload in bad_quizzes:
            res = self.client.post(self.quizzes_url, payload, format="json")
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, f"Expected 400 for {payload}")

        # Invalid question payloads (via nested /quizzes/{id}/questions/ and /questions/)
        bad_questions = [
            {"text": "Only 3 options", "options": ["A", "B", "C"], "correct_option": 0},
            {"text": "5 options", "options": ["A", "B", "C", "D", "E"], "correct_option": 0},
            {"text": "Blank option", "options": ["A", "", "C", "D"], "correct_option": 0},
            {"text": "Bool key", "options": ["A", "B", "C", "D"], "correct_option": True},
            {"text": "Key 4", "options": ["A", "B", "C", "D"], "correct_option": 4},
            {"text": "Key -1", "options": ["A", "B", "C", "D"], "correct_option": -1},
            {"text": "   ", "options": ["A", "B", "C", "D"], "correct_option": 0},
        ]
        for q_payload in bad_questions:
            res = self.client.post(
                f"{self.quizzes_url}{self.quiz.id}/questions/",
                q_payload,
                format="json",
            )
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, f"Expected 400 for {q_payload}")

        # Standalone POST /questions/ without quiz field -> 400
        no_quiz_res = self.client.post(
            self.questions_url,
            {"text": "Orphan?", "options": ["A", "B", "C", "D"], "correct_option": 1},
            format="json",
        )
        self.assertEqual(no_quiz_res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_defensive_uuid_and_boolean_filters_and_invalid_path_identifiers(self):
        self.client.force_authenticate(user=self.admin_user)

        # Malformed UUID / SQLi query strings must return 200 with 0 results (never 500)
        malicious_queries = [
            f"{self.quizzes_url}?subject=not-a-uuid",
            f"{self.quizzes_url}?subject=' OR 1=1--",
            f"{self.quizzes_url}?is_active=maybe",
            f"{self.questions_url}?quiz=invalid-uuid",
            f"{self.questions_url}?subject=invalid-uuid",
            f"{self.sessions_url}?student=invalid-uuid",
            f"{self.sessions_url}?is_submitted=unknown",
            f"{self.attempts_url}?quiz=invalid-uuid",
            f"{self.attempts_url}?student=invalid-uuid",
            f"{self.attempts_url}?passed=notabool",
        ]
        for url in malicious_queries:
            res = self.client.get(url)
            self.assertEqual(res.status_code, status.HTTP_200_OK, f"Expected 200 on {url}")
            self.assertEqual(res.json()["count"], 0, f"Expected 0 count on {url}")

        # Malformed UUID path parameters must return 404 Not Found
        bad_paths = [
            f"{self.quizzes_url}not-a-uuid/",
            f"{self.questions_url}not-a-uuid/",
            f"{self.sessions_url}not-a-uuid/",
            f"{self.attempts_url}not-a-uuid/",
        ]
        for path in bad_paths:
            res = self.client.get(path)
            self.assertEqual(res.status_code, status.HTTP_404_NOT_FOUND, f"Expected 404 on {path}")

        # Inactive quizzes are invisible (404) to students on detail and start
        inactive_quiz = self.create_quiz(title="Draft Hidden Quiz", is_active=False)
        self.populate_bank(inactive_quiz, count=3)
        self.client.force_authenticate(user=self.student_user)
        self.assertEqual(
            self.client.get(f"{self.quizzes_url}{inactive_quiz.id}/").status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.client.post(f"{self.quizzes_url}{inactive_quiz.id}/start/").status_code,
            status.HTTP_404_NOT_FOUND,
        )
