from rest_framework import status

from project.assessments.tests.base import BaseAssessmentsTestCase


def _collect_all_dict_keys(node, collected=None):
    """Recursively collect every JSON object key across nested dicts and lists."""
    if collected is None:
        collected = set()
    if isinstance(node, dict):
        for k, v in node.items():
            collected.add(str(k))
            _collect_all_dict_keys(v, collected)
    elif isinstance(node, list):
        for item in node:
            _collect_all_dict_keys(item, collected)
    return collected


class AssessmentRBACAndAntiCheatTestCase(BaseAssessmentsTestCase):
    """Tier 1: Dual-role RBAC enforcement, server-side answer key concealment (REQ-SEC-004), and tenant isolation."""

    def setUp(self):
        super().setUp()
        self.quiz = self.create_quiz(question_count=3)
        self.questions = self.populate_bank(self.quiz, count=6)

    def test_anonymous_requests_rejected_with_401_across_protected_endpoints(self):
        protected_gets = [
            self.quizzes_url,
            f"{self.quizzes_url}{self.quiz.id}/",
            self.questions_url,
            f"{self.quizzes_url}{self.quiz.id}/questions/",
            self.sessions_url,
            self.attempts_url,
            f"{self.attempts_url}summary/",
        ]
        for url in protected_gets:
            res = self.client.get(url)
            self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED, f"Expected 401 on GET {url}")

        res_start = self.client.post(f"{self.quizzes_url}{self.quiz.id}/start/")
        self.assertEqual(res_start.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_inactive_authenticated_account_rejected_with_403_across_endpoints(self):
        self.client.force_authenticate(user=self.inactive_student)
        self.assertEqual(self.client.get(self.quizzes_url).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.get(self.questions_url).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.get(self.sessions_url).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.get(self.attempts_url).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(
            self.client.post(f"{self.quizzes_url}{self.quiz.id}/start/").status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_question_bank_endpoints_strictly_forbidden_to_students(self):
        """Students must NEVER be able to read or mutate raw Question Bank items."""
        self.client.force_authenticate(user=self.student_user)
        q_obj = self.questions[0]

        self.assertEqual(self.client.get(self.questions_url).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(
            self.client.get(f"{self.questions_url}{q_obj.id}/").status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.get(f"{self.quizzes_url}{self.quiz.id}/questions/").status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.post(
                self.questions_url,
                {
                    "quiz": str(self.quiz.id),
                    "text": "Injected?",
                    "options": ["A", "B", "C", "D"],
                    "correct_option": 0,
                },
                format="json",
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.delete(f"{self.questions_url}{q_obj.id}/").status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_student_forbidden_from_quiz_mutations_while_admin_has_full_crud(self):
        self.client.force_authenticate(user=self.student_user)
        payload = {
            "subject": str(self.subject.id),
            "title": "Unauthorized Quiz",
            "question_count": 5,
            "time_limit_minutes": 15,
            "passing_score": 75,
        }
        self.assertEqual(
            self.client.post(self.quizzes_url, payload, format="json").status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.patch(
                f"{self.quizzes_url}{self.quiz.id}/",
                {"question_count": 2},
                format="json",
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.delete(f"{self.quizzes_url}{self.quiz.id}/").status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Admin succeeds on full CRUD
        self.client.force_authenticate(user=self.admin_user)
        create_res = self.client.post(self.quizzes_url, payload, format="json")
        self.assertEqual(create_res.status_code, status.HTTP_201_CREATED)
        new_id = create_res.json()["id"]

        patch_res = self.client.patch(
            f"{self.quizzes_url}{new_id}/",
            {"question_count": 8},
            format="json",
        )
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)
        self.assertEqual(patch_res.json()["question_count"], 8)

        del_res = self.client.delete(f"{self.quizzes_url}{new_id}/")
        self.assertEqual(del_res.status_code, status.HTTP_204_NO_CONTENT)

    def test_zero_answer_key_or_explanation_leakage_across_all_pre_submission_payloads(self):
        """
        REQ-SEC-004 Adversarial Seal Check:
        Recursively inspect every JSON payload accessible to a Student prior to exam submission.
        None may contain 'correct_option', 'explanation', or 'question_snapshots'.
        """
        self.client.force_authenticate(user=self.student_user)
        forbidden_keys = {"correct_option", "explanation", "question_snapshots"}

        # 1. Quiz list
        list_res = self.client.get(self.quizzes_url)
        self.assertEqual(list_res.status_code, status.HTTP_200_OK)
        self.assertTrue(_collect_all_dict_keys(list_res.json()).isdisjoint(forbidden_keys))

        # 2. Quiz detail (Student must NOT receive nested bank questions)
        detail_res = self.client.get(f"{self.quizzes_url}{self.quiz.id}/")
        self.assertEqual(detail_res.status_code, status.HTTP_200_OK)
        self.assertNotIn("questions", detail_res.json())
        self.assertTrue(_collect_all_dict_keys(detail_res.json()).isdisjoint(forbidden_keys))

        # 3. Start attempt (/start/ and /start-attempt/)
        start_res = self.client.post(f"{self.quizzes_url}{self.quiz.id}/start/")
        self.assertEqual(start_res.status_code, status.HTTP_201_CREATED)
        session_payload = start_res.json()
        self.assertEqual(len(session_payload["questions"]), 3)
        self.assertTrue(_collect_all_dict_keys(session_payload).isdisjoint(forbidden_keys))
        for q_item in session_payload["questions"]:
            self.assertEqual(set(q_item.keys()), {"id", "text", "options"})

        alias_res = self.client.post(f"{self.quizzes_url}{self.quiz.id}/start-attempt/")
        self.assertEqual(alias_res.status_code, status.HTTP_201_CREATED)
        self.assertTrue(_collect_all_dict_keys(alias_res.json()).isdisjoint(forbidden_keys))

        # 4. Session list, session retrieve, and save-progress
        session_id = session_payload["id"]
        first_qid = session_payload["questions"][0]["id"]

        sess_list_res = self.client.get(self.sessions_url)
        self.assertEqual(sess_list_res.status_code, status.HTTP_200_OK)
        self.assertTrue(_collect_all_dict_keys(sess_list_res.json()).isdisjoint(forbidden_keys))

        sess_get_res = self.client.get(f"{self.sessions_url}{session_id}/")
        self.assertEqual(sess_get_res.status_code, status.HTTP_200_OK)
        self.assertTrue(_collect_all_dict_keys(sess_get_res.json()).isdisjoint(forbidden_keys))

        progress_res = self.client.patch(
            f"{self.sessions_url}{session_id}/save-progress/",
            {"answers": {first_qid: 1}},
            format="json",
        )
        self.assertEqual(progress_res.status_code, status.HTTP_200_OK)
        self.assertTrue(_collect_all_dict_keys(progress_res.json()).isdisjoint(forbidden_keys))

        # 5. ONLY after POST /submit/ are correct_option and explanation revealed in answers_breakdown
        submit_res = self.client.post(
            f"{self.sessions_url}{session_id}/submit/",
            {"answers": {first_qid: 1}},
            format="json",
        )
        self.assertEqual(submit_res.status_code, status.HTTP_200_OK)
        breakdown = submit_res.json()["answers_breakdown"]
        self.assertEqual(len(breakdown), 3)
        self.assertIn("correct_option", breakdown[0])
        self.assertIn("explanation", breakdown[0])

    def test_admin_quiz_retrieve_includes_full_question_bank_for_authoring(self):
        self.client.force_authenticate(user=self.admin_user)
        res = self.client.get(f"{self.quizzes_url}{self.quiz.id}/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.json()
        self.assertIn("questions", data)
        self.assertEqual(len(data["questions"]), 6)
        self.assertIn("correct_option", data["questions"][0])
        self.assertIn("explanation", data["questions"][0])

    def test_cross_student_session_and_attempt_isolation_and_admin_impersonation_guard(self):
        # Student 1 starts a session
        self.client.force_authenticate(user=self.student_user)
        start_res = self.client.post(f"{self.quizzes_url}{self.quiz.id}/start/")
        session_id = start_res.json()["id"]
        first_qid = start_res.json()["questions"][0]["id"]

        # Student 2 cannot view, save-progress, or submit Student 1's session (404 Not Found)
        self.client.force_authenticate(user=self.second_student)
        self.assertEqual(
            self.client.get(f"{self.sessions_url}{session_id}/").status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.client.patch(
                f"{self.sessions_url}{session_id}/save-progress/",
                {"answers": {first_qid: 0}},
                format="json",
            ).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.client.post(
                f"{self.sessions_url}{session_id}/submit/",
                {"answers": {first_qid: 0}},
                format="json",
            ).status_code,
            status.HTTP_404_NOT_FOUND,
        )

        # Admin can inspect Student 1's session for telemetry, but CANNOT submit answers on Student 1's behalf
        self.client.force_authenticate(user=self.admin_user)
        self.assertEqual(
            self.client.get(f"{self.sessions_url}{session_id}/").status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            self.client.post(
                f"{self.sessions_url}{session_id}/submit/",
                {"answers": {first_qid: 0}},
                format="json",
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Student 1 submits their own session
        self.client.force_authenticate(user=self.student_user)
        sub_res = self.client.post(
            f"{self.sessions_url}{session_id}/submit/",
            {"answers": {first_qid: 1}},
            format="json",
        )
        attempt_id = sub_res.json()["id"]

        # Student 2 sees 0 attempts in their list and 404 on Student 1's attempt detail
        self.client.force_authenticate(user=self.second_student)
        s2_list = self.client.get(self.attempts_url)
        self.assertEqual(s2_list.json()["count"], 0)
        self.assertEqual(
            self.client.get(f"{self.attempts_url}{attempt_id}/").status_code,
            status.HTTP_404_NOT_FOUND,
        )

        # Admin sees all attempts in audit ledger and summary
        self.client.force_authenticate(user=self.admin_user)
        adm_list = self.client.get(self.attempts_url)
        self.assertEqual(adm_list.json()["count"], 1)
        adm_detail = self.client.get(f"{self.attempts_url}{attempt_id}/")
        self.assertEqual(adm_detail.status_code, status.HTTP_200_OK)
        self.assertEqual(len(adm_detail.json()["answers_breakdown"]), 3)

    def test_attempt_audit_ledger_is_strictly_immutable_via_api(self):
        """REQ-FUNC-016: Completed QuizAttempt audit records cannot be forged, altered, or deleted via REST."""
        self.client.force_authenticate(user=self.student_user)
        session_id = self.client.post(f"{self.quizzes_url}{self.quiz.id}/start/").json()["id"]
        attempt_id = self.client.post(f"{self.sessions_url}{session_id}/submit/", {}, format="json").json()["id"]

        for actor in (self.student_user, self.admin_user):
            self.client.force_authenticate(user=actor)
            self.assertEqual(
                self.client.post(self.attempts_url, {}, format="json").status_code,
                status.HTTP_405_METHOD_NOT_ALLOWED,
            )
            self.assertEqual(
                self.client.patch(
                    f"{self.attempts_url}{attempt_id}/",
                    {"score_percent": 100},
                    format="json",
                ).status_code,
                status.HTTP_405_METHOD_NOT_ALLOWED,
            )
            self.assertEqual(
                self.client.delete(f"{self.attempts_url}{attempt_id}/").status_code,
                status.HTTP_405_METHOD_NOT_ALLOWED,
            )
