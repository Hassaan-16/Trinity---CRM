from io import StringIO

from django.contrib import admin
from django.core.management import call_command
from rest_framework import status

from project.assessments.models import ExamSession, Question, Quiz, QuizAttempt
from project.assessments.tests.base import BaseAssessmentsTestCase
from project.curriculum.models import Subject, SubjectCategory


class AssessmentAdminAndSeedTestCase(BaseAssessmentsTestCase):
    """Verification of Django Admin registrations, seed_assessments idempotency, and end-to-end EASA workflow."""

    def test_django_admin_registrations_and_attempt_add_lock(self):
        for model in (Quiz, Question, ExamSession, QuizAttempt):
            self.assertIn(model, admin.site._registry)

        attempt_admin = admin.site._registry[QuizAttempt]
        self.assertFalse(attempt_admin.has_add_permission(None))

        self.client.force_login(self.admin_user)
        for admin_path in (
            "/admin/assessments/quiz/",
            "/admin/assessments/quiz/add/",
            "/admin/assessments/question/",
            "/admin/assessments/examsession/",
            "/admin/assessments/quizattempt/",
        ):
            res = self.client.get(admin_path)
            self.assertEqual(res.status_code, 200, f"Admin view failed at {admin_path}")

    def test_seed_assessments_auto_bootstraps_curriculum_and_is_idempotent(self):
        Subject.objects.all().delete()
        self.assertEqual(Subject.objects.count(), 0)

        out1 = StringIO()
        call_command("seed_assessments", stdout=out1)

        self.assertEqual(Subject.objects.count(), 24)
        self.assertEqual(Subject.objects.filter(category=SubjectCategory.COURSE).count(), 6)
        self.assertEqual(Subject.objects.filter(category=SubjectCategory.MODULE).count(), 18)
        self.assertEqual(Quiz.objects.count(), 24)
        self.assertEqual(Question.objects.count(), 62)

        # Every seeded quiz complies with 75% EASA pass benchmark and every question has 4 options
        for qz in Quiz.objects.all():
            self.assertEqual(qz.passing_score, 75)
            self.assertGreaterEqual(qz.questions.count(), 1)
        for q in Question.objects.all():
            self.assertEqual(len(q.options), 4)
            self.assertIn(q.correct_option, (0, 1, 2, 3))

        # Second invocation is 100% idempotent (updates in place, zero duplicates)
        out2 = StringIO()
        call_command("seed_assessments", stdout=out2)
        self.assertEqual(Quiz.objects.count(), 24)
        self.assertEqual(Question.objects.count(), 62)

        # --clear resets and re-seeds cleanly
        out3 = StringIO()
        call_command("seed_assessments", "--clear", stdout=out3)
        self.assertEqual(Quiz.objects.count(), 24)
        self.assertEqual(Question.objects.count(), 62)

    def test_end_to_end_seeded_easa_exam_workflow_and_summary_telemetry(self):
        Subject.objects.all().delete()
        call_command("seed_assessments", stdout=StringIO())

        sms_quiz = Quiz.objects.get(subject__code="EASA-SMS-HF")

        # 1. Student 1 starts SMS+HF quiz and answers all sampled questions using official DB keys -> 100% PASS
        self.client.force_authenticate(user=self.student_user)
        start_1 = self.client.post(f"{self.quizzes_url}{sms_quiz.id}/start/")
        self.assertEqual(start_1.status_code, status.HTTP_201_CREATED)
        s1_data = start_1.json()
        self.assertEqual(s1_data["total_questions"], 5)

        key_map = {
            str(q.id): q.correct_option
            for q in Question.objects.filter(quiz=sms_quiz)
        }
        perfect_answers = {q["id"]: key_map[q["id"]] for q in s1_data["questions"]}

        sub_1 = self.client.post(
            f"{self.sessions_url}{s1_data['id']}/submit/",
            {"answers": perfect_answers},
            format="json",
        )
        self.assertEqual(sub_1.status_code, status.HTTP_200_OK)
        self.assertEqual(sub_1.json()["score_percent"], 100)
        self.assertTrue(sub_1.json()["passed"])
        self.assertTrue(sub_1.json()["confetti"])

        # 2. Student 2 starts SMS+HF quiz and submits blank answers -> 0% FAIL
        self.client.force_authenticate(user=self.second_student)
        start_2 = self.client.post(f"{self.quizzes_url}{sms_quiz.id}/start-attempt/")
        sub_2 = self.client.post(
            f"{self.sessions_url}{start_2.json()['id']}/submit/",
            {"answers": {}},
            format="json",
        )
        self.assertEqual(sub_2.status_code, status.HTTP_200_OK)
        self.assertEqual(sub_2.json()["score_percent"], 0)
        self.assertFalse(sub_2.json()["passed"])
        self.assertFalse(sub_2.json()["confetti"])

        # 3. Admin queries ledger summary & filters
        self.client.force_authenticate(user=self.admin_user)
        summary_res = self.client.get(f"{self.attempts_url}summary/")
        self.assertEqual(summary_res.status_code, status.HTTP_200_OK)
        self.assertEqual(
            summary_res.json(),
            {
                "total_attempts": 2,
                "passed_attempts": 1,
                "failed_attempts": 1,
                "pass_rate_percent": 50,
                "average_score_percent": 50.0,
            },
        )

        passed_only = self.client.get(f"{self.attempts_url}?passed=true")
        self.assertEqual(passed_only.json()["count"], 1)
        self.assertEqual(passed_only.json()["results"][0]["student_email"], self.student_user.email)
