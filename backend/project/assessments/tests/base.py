from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from project.assessments.models import Question, Quiz
from project.curriculum.models import Subject, SubjectCategory, SubjectStatus
from project.users.models import UserRole

User = get_user_model()


class BaseAssessmentsTestCase(TestCase):
    """Shared base fixture providing dual-role users, canonical endpoints, and assessment factories."""

    def setUp(self):
        super().setUp()
        self.client = APIClient()

        self.admin_user = User.objects.create_superuser(
            email="registrar.admin@trinityaviation.com",
            password="AdminPassword123!",
            full_name="Chief Registrar",
            role=UserRole.ADMIN,
        )

        self.student_user = User.objects.create_user(
            email="candidate.one@trinityaviation.com",
            password="StudentPassword123!",
            full_name="Candidate One",
            place_of_birth_country="Germany",
            role=UserRole.STUDENT,
        )

        self.second_student = User.objects.create_user(
            email="candidate.two@trinityaviation.com",
            password="StudentPassword123!",
            full_name="Candidate Two",
            place_of_birth_country="France",
            role=UserRole.STUDENT,
        )

        self.inactive_student = User.objects.create_user(
            email="inactive.cadet@trinityaviation.com",
            password="StudentPassword123!",
            full_name="Inactive Cadet",
            role=UserRole.STUDENT,
            is_active=False,
        )

        self.root_url = "/api/v1/assessments/"
        self.quizzes_url = "/api/v1/assessments/quizzes/"
        self.questions_url = "/api/v1/assessments/questions/"
        self.sessions_url = "/api/v1/assessments/sessions/"
        self.attempts_url = "/api/v1/assessments/attempts/"

        self.subject = self.create_subject(code="EASA-SMS-HF", category=SubjectCategory.COURSE)

    def create_subject(self, code="PART66-M01", category=SubjectCategory.MODULE, **kwargs) -> Subject:
        defaults = {
            "title": f"Subject {code}",
            "category": category,
            "subcategory": "EASA PART-145" if category == SubjectCategory.COURSE else "EASA PART-66",
            "description": "EASA regulatory subject for assessment testing.",
            "price": Decimal("249.00"),
            "duration": "28 Hours",
            "status": SubjectStatus.ACTIVE,
            "icon": "ShieldCheck",
        }
        defaults.update(kwargs)
        return Subject.objects.create(code=code, **defaults)

    def create_quiz(self, subject=None, title="Quiz 1: Regulatory Foundations", **kwargs) -> Quiz:
        defaults = {
            "description": "Standard EASA Part-66 / Part-145 multiple-choice examination.",
            "time_limit_minutes": 15,
            "passing_score": 75,
            "question_count": 4,
            "is_active": True,
        }
        defaults.update(kwargs)
        return Quiz.objects.create(subject=subject or self.subject, title=title, **defaults)

    def create_question(self, quiz: Quiz, idx: int = 1, correct_option: int = 1, **kwargs) -> Question:
        defaults = {
            "text": f"Sample EASA examination question #{idx}?",
            "options": [
                f"Option A for Q{idx}",
                f"Option B for Q{idx}",
                f"Option C for Q{idx}",
                f"Option D for Q{idx}",
            ],
            "correct_option": correct_option,
            "explanation": f"Official EASA regulatory reference rationale for Q{idx}.",
            "order": idx,
            "is_active": True,
        }
        defaults.update(kwargs)
        return Question.objects.create(quiz=quiz, **defaults)

    def populate_bank(self, quiz: Quiz, count: int = 8, correct_option: int = 1) -> list[Question]:
        return [
            self.create_question(quiz=quiz, idx=i, correct_option=(i + correct_option) % 4)
            for i in range(1, count + 1)
        ]
