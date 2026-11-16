from django.contrib import admin

from project.curriculum.models import Book, Note, Subject


class BookInline(admin.TabularInline):
    model = Book
    extra = 0
    fields = ["title", "format", "file", "file_name", "file_size", "pages"]


class NoteInline(admin.TabularInline):
    model = Note
    extra = 0
    fields = ["order", "title", "read_time", "content"]


@admin.register(Subject)
class SubjectAdmin(admin.ModelAdmin):
    inlines = [BookInline, NoteInline]
    list_display = ["code", "title", "category", "subcategory", "price", "duration", "status"]
    list_filter = ["category", "status", "created_at"]
    search_fields = ["code", "title", "description"]
    ordering = ["category", "code"]


@admin.register(Book)
class BookAdmin(admin.ModelAdmin):
    list_display = ["title", "subject", "format", "file_name", "file_size", "pages", "created_at"]
    list_filter = ["format", "subject__category"]
    search_fields = ["title", "file_name", "subject__code", "subject__title"]
    ordering = ["created_at"]


@admin.register(Note)
class NoteAdmin(admin.ModelAdmin):
    list_display = ["order", "title", "subject", "read_time", "created_at"]
    list_filter = ["subject__category"]
    search_fields = ["title", "content", "subject__code", "subject__title"]
    ordering = ["order", "created_at"]
