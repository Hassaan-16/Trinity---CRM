import os
import uuid
from decimal import Decimal

import django_filters
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Count
from django.http import FileResponse, Http404
from django.utils.text import slugify
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters, status, viewsets
from rest_framework.decorators import action
from rest_framework.negotiation import DefaultContentNegotiation
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from project.core.paginations import PageNumberPagination
from project.curriculum.models import Book, Note, Subject
from .permissions import IsAdminOrAuthenticatedReadOnly
from .serializers import (
    BookSerializer,
    NoteSerializer,
    SubjectCreateUpdateSerializer,
    SubjectDetailSerializer,
    SubjectListSerializer,
)


class BookContentNegotiation(DefaultContentNegotiation):
    """
    Custom content negotiation for BookViewSet.
    Disables URL_FORMAT_OVERRIDE (?format=...) so that the ?format= query parameter
    is not intercepted as a response renderer format suffix, allowing BookFilter to
    filter books by their format field (e.g. ?format=PDF) without triggering DRF 404 errors.
    """
    class settings:
        URL_FORMAT_OVERRIDE = None


class CurriculumPagination(PageNumberPagination):
    """
    Pagination for curriculum domain.
    Default page size is 50 to return standard full catalogs (e.g. 18 modules, 25 books)
    in a single page while still supporting pagination boundaries (e.g. ?page=999 -> 404).
    """
    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 100


class CurriculumRootView(APIView):
    """Preserves Phase 1 root scaffold endpoint verification at /api/v1/curriculum/."""
    permission_classes = [AllowAny]

    def get(self, request):
        return Response({
            "module": "curriculum",
            "status": "scaffolded",
            "version": "v1",
            "description": "EASA Part-66 Modules & Part-145 Courses domain",
        })


class SubjectFilter(django_filters.FilterSet):
    """
    FilterSet for Subject queries.
    Uses CharFilter for category and status to ensure unknown choices or malicious query strings
    gracefully return an empty result set (HTTP 200 with 0 count) rather than HTTP 400 Bad Request.
    """
    category = django_filters.CharFilter(field_name="category", lookup_expr="exact")
    status = django_filters.CharFilter(field_name="status", lookup_expr="exact")

    class Meta:
        model = Subject
        fields = ["category", "status"]


class BookFilter(django_filters.FilterSet):
    """
    FilterSet for Book queries.
    - Validates UUID format in filter_subject so non-UUID values or SQLi strings safely
      return queryset.none() (HTTP 200 with count 0) instead of throwing an unhandled
      Django ValidationError (HTTP 500).
    - Filters format using icontains to support format queries like ?format=PDF against
      stored values such as 'PDF (upload)' or 'PDF'.
    """
    subject = django_filters.CharFilter(method="filter_subject")
    format = django_filters.CharFilter(field_name="format", lookup_expr="icontains")

    class Meta:
        model = Book
        fields = ["subject", "format"]

    def filter_subject(self, queryset, name, value):
        try:
            uuid.UUID(str(value))
        except (ValueError, TypeError, AttributeError):
            return queryset.none()
        return queryset.filter(subject_id=value)


class NoteFilter(django_filters.FilterSet):
    """
    FilterSet for Note queries.
    Validates UUID format in filter_subject so non-UUID values or SQLi strings safely
    return queryset.none() (HTTP 200 with count 0) instead of throwing an unhandled
    Django ValidationError (HTTP 500).
    """
    subject = django_filters.CharFilter(method="filter_subject")

    class Meta:
        model = Note
        fields = ["subject"]

    def filter_subject(self, queryset, name, value):
        try:
            uuid.UUID(str(value))
        except (ValueError, TypeError, AttributeError):
            return queryset.none()
        return queryset.filter(subject_id=value)


class SubjectViewSet(viewsets.ModelViewSet):
    """
    ViewSet for Subject entities.
    - Read access: Authenticated students and admins.
    - Write access: Restricted to administrators.
    - Endpoints:
        GET /api/v1/curriculum/subjects/
        POST /api/v1/curriculum/subjects/
        GET /api/v1/curriculum/subjects/{id}/
        PUT /api/v1/curriculum/subjects/{id}/
        PATCH /api/v1/curriculum/subjects/{id}/
        DELETE /api/v1/curriculum/subjects/{id}/
        GET /api/v1/curriculum/subjects/{id}/books/
        POST /api/v1/curriculum/subjects/{id}/books/
        GET /api/v1/curriculum/subjects/{id}/notes/
        POST /api/v1/curriculum/subjects/{id}/notes/
    """
    permission_classes = [IsAdminOrAuthenticatedReadOnly]
    pagination_class = CurriculumPagination
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_class = SubjectFilter
    search_fields = ["code", "title", "description", "subcategory"]
    ordering_fields = ["code", "title", "price", "created_at"]
    ordering = ["category", "code"]

    def get_queryset(self):
        return (
            Subject.objects.annotate(
                books_count=Count("books", distinct=True),
                notes_count=Count("notes", distinct=True),
            )
            .prefetch_related("books", "notes")
            .all()
        )

    def get_serializer_class(self):
        if self.action in ["create", "update", "partial_update"]:
            return SubjectCreateUpdateSerializer
        if self.action == "retrieve":
            return SubjectDetailSerializer
        return SubjectListSerializer

    def get_object(self):
        try:
            return super().get_object()
        except (DjangoValidationError, ValueError):
            raise Http404("Invalid subject identifier.")

    @action(detail=True, methods=["get", "post"])
    def books(self, request, pk=None):
        subject = self.get_object()
        if request.method == "POST":
            serializer = BookSerializer(data=request.data, context={"request": request, "subject": subject})
            serializer.is_valid(raise_exception=True)
            serializer.save(subject=subject)
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        books = subject.books.all().order_by("created_at")
        serializer = BookSerializer(books, many=True, context={"request": request})
        return Response(serializer.data)

    @action(detail=True, methods=["get", "post"])
    def notes(self, request, pk=None):
        subject = self.get_object()
        if request.method == "POST":
            serializer = NoteSerializer(data=request.data, context={"request": request, "subject": subject})
            serializer.is_valid(raise_exception=True)
            serializer.save(subject=subject)
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        notes = subject.notes.all().order_by("order", "created_at")
        serializer = NoteSerializer(notes, many=True, context={"request": request})
        return Response(serializer.data)


class BookViewSet(viewsets.ModelViewSet):
    """
    ViewSet for Book entities.
    - Read access: Authenticated students and admins.
    - Write access: Restricted to administrators.
    - View action: GET /api/v1/curriculum/books/{id}/view/ returns inline PDF stream.
      Strictly NO download endpoints, actions, or attachment headers.
    """
    permission_classes = [IsAdminOrAuthenticatedReadOnly]
    pagination_class = CurriculumPagination
    format_kwarg = None
    content_negotiation_class = BookContentNegotiation
    queryset = Book.objects.select_related("subject").all()
    serializer_class = BookSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_class = BookFilter
    search_fields = ["title", "file_name"]
    ordering_fields = ["created_at", "title", "pages"]
    ordering = ["created_at"]

    def get_object(self):
        try:
            return super().get_object()
        except (DjangoValidationError, ValueError):
            raise Http404("Invalid book identifier.")

    @action(detail=True, methods=["get", "head"])
    def view(self, request, pk=None):
        book = self.get_object()
        if not book.file or not bool(book.file.name):
            return Response(
                {"detail": "No file attached to this book record."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if book.file_name and book.file_name.strip():
            filename = book.file_name.strip()
        elif hasattr(book.file, "name") and book.file.name:
            filename = os.path.basename(book.file.name)
        else:
            filename = f"{slugify(book.title) or 'technical_handbook'}.pdf"

        if not filename.lower().endswith(".pdf"):
            filename = f"{filename}.pdf"

        try:
            file_handle = book.file.open("rb")
        except (FileNotFoundError, OSError, ValueError):
            return Response(
                {"detail": "File not found on storage."},
                status=status.HTTP_404_NOT_FOUND,
            )

        return FileResponse(
            file_handle,
            as_attachment=False,
            content_type="application/pdf",
            filename=filename,
        )


class NoteViewSet(viewsets.ModelViewSet):
    """
    ViewSet for Note entities.
    - Read access: Authenticated students and admins.
    - Write access: Restricted to administrators.
    """
    permission_classes = [IsAdminOrAuthenticatedReadOnly]
    pagination_class = CurriculumPagination
    queryset = Note.objects.select_related("subject").all()
    serializer_class = NoteSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_class = NoteFilter
    search_fields = ["title", "content"]
    ordering_fields = ["order", "created_at", "title"]
    ordering = ["order", "created_at"]

    def get_object(self):
        try:
            return super().get_object()
        except (DjangoValidationError, ValueError):
            raise Http404("Invalid note identifier.")
