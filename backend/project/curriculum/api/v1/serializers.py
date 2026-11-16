from decimal import Decimal

from rest_framework import serializers

from project.curriculum.models import (
    Book,
    Note,
    Subject,
    SubjectCategory,
    SubjectStatus,
)


class BookSerializer(serializers.ModelSerializer):
    """
    Serializer for technical books. View-only: exposes view_url, strictly omits download_url.
    """
    subject = serializers.PrimaryKeyRelatedField(
        queryset=Subject.objects.all(),
        required=False,
    )
    view_url = serializers.SerializerMethodField(read_only=True)
    file = serializers.FileField(required=False, allow_null=True)
    file_name = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    file_size = serializers.CharField(max_length=50, required=False, allow_blank=True, default="")
    pages = serializers.IntegerField(default=0, min_value=0, required=False)

    class Meta:
        model = Book
        fields = [
            "id",
            "subject",
            "title",
            "format",
            "file",
            "file_name",
            "file_size",
            "pages",
            "view_url",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at", "view_url"]

    def get_view_url(self, obj):
        return f"/api/v1/curriculum/books/{obj.pk}/view/"

    def validate(self, attrs):
        if not self.instance and "subject" not in attrs and "subject" not in self.context:
            raise serializers.ValidationError({"subject": ["This field is required."]})
        return attrs


class NoteSerializer(serializers.ModelSerializer):
    """
    Serializer for high-yield revision study notes.
    """
    subject = serializers.PrimaryKeyRelatedField(
        queryset=Subject.objects.all(),
        required=False,
    )
    order = serializers.IntegerField(default=0, min_value=0, required=False)

    class Meta:
        model = Note
        fields = [
            "id",
            "subject",
            "title",
            "read_time",
            "content",
            "order",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate(self, attrs):
        if not self.instance and "subject" not in attrs and "subject" not in self.context:
            raise serializers.ValidationError({"subject": ["This field is required."]})
        return attrs


class SubjectListSerializer(serializers.ModelSerializer):
    """
    Serializer for Subject catalog listings. STRICTLY NO recertification fields.
    """
    books_count = serializers.SerializerMethodField(read_only=True)
    notes_count = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = Subject
        fields = [
            "id",
            "code",
            "title",
            "category",
            "subcategory",
            "description",
            "price",
            "duration",
            "status",
            "icon",
            "books_count",
            "notes_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_books_count(self, obj):
        if hasattr(obj, "books_count"):
            return obj.books_count
        return obj.books.count()

    def get_notes_count(self, obj):
        if hasattr(obj, "notes_count"):
            return obj.notes_count
        return obj.notes.count()


class SubjectDetailSerializer(serializers.ModelSerializer):
    """
    Detailed representation of a Subject, nesting full books and notes arrays.
    STRICTLY NO recertification fields.
    """
    books = BookSerializer(many=True, read_only=True)
    notes = NoteSerializer(many=True, read_only=True)
    books_count = serializers.SerializerMethodField(read_only=True)
    notes_count = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = Subject
        fields = [
            "id",
            "code",
            "title",
            "category",
            "subcategory",
            "description",
            "price",
            "duration",
            "status",
            "icon",
            "books_count",
            "notes_count",
            "books",
            "notes",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_books_count(self, obj):
        if hasattr(obj, "books_count"):
            return obj.books_count
        return obj.books.count()

    def get_notes_count(self, obj):
        if hasattr(obj, "notes_count"):
            return obj.notes_count
        return obj.notes.count()


class SubjectCreateUpdateSerializer(serializers.ModelSerializer):
    """
    Validation serializer for Subject creation and administrative updates.
    """
    price = serializers.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"), required=False)

    class Meta:
        model = Subject
        fields = [
            "id",
            "code",
            "title",
            "category",
            "subcategory",
            "description",
            "price",
            "duration",
            "status",
            "icon",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_code(self, value):
        if not value or not value.strip():
            raise serializers.ValidationError("Subject code is required.")
        val = value.strip()
        if len(val) > 50:
            raise serializers.ValidationError("Subject code cannot exceed 50 characters.")
        qs = Subject.objects.filter(code__iexact=val)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError(f"Subject with code '{val}' already exists.")
        return val

    def validate_price(self, value):
        if value is not None and value < Decimal("0.00"):
            raise serializers.ValidationError("Price must be greater than or equal to 0.00.")
        return value

    def validate_category(self, value):
        if value not in SubjectCategory.values:
            raise serializers.ValidationError(
                f"'{value}' is not a valid choice. Must be one of: {SubjectCategory.values}"
            )
        return value

    def validate_status(self, value):
        if value not in SubjectStatus.values:
            raise serializers.ValidationError(
                f"'{value}' is not a valid choice. Must be one of: {SubjectStatus.values}"
            )
        return value
