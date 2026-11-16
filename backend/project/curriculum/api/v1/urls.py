from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import BookViewSet, CurriculumRootView, NoteViewSet, SubjectViewSet

router = DefaultRouter()
router.register(r"subjects", SubjectViewSet, basename="subject")
router.register(r"books", BookViewSet, basename="book")
router.register(r"notes", NoteViewSet, basename="note")

urlpatterns = [
    path("", CurriculumRootView.as_view(), name="curriculum-root"),
    path("", include(router.urls)),
]
