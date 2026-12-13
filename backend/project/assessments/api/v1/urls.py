from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    AssessmentsRootView,
    ExamSessionViewSet,
    QuestionViewSet,
    QuizAttemptViewSet,
    QuizViewSet,
)

router = DefaultRouter()
router.register(r"quizzes", QuizViewSet, basename="quiz")
router.register(r"questions", QuestionViewSet, basename="question")
router.register(r"sessions", ExamSessionViewSet, basename="exam-session")
router.register(r"attempts", QuizAttemptViewSet, basename="quiz-attempt")

urlpatterns = [
    path("", AssessmentsRootView.as_view(), name="assessments-root"),
    path("", include(router.urls)),
]
