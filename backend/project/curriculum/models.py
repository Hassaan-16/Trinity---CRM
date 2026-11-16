from decimal import Decimal
from django.db import models

from project.core.models import BaseModel


class SubjectCategory(models.TextChoices):
    COURSE = "course", "EASA Part-145 / Part-M Course"
    MODULE = "module", "EASA Part-66 Basic Module"


class SubjectStatus(models.TextChoices):
    ACTIVE = "Active", "Active"
    DRAFT = "Draft", "Draft"
    ARCHIVED = "Archived", "Archived"


class Subject(BaseModel):
    code = models.CharField(max_length=50, unique=True, db_index=True)
    title = models.CharField(max_length=255)
    category = models.CharField(max_length=20, choices=SubjectCategory.choices, db_index=True)
    subcategory = models.CharField(max_length=100, blank=True, default="")
    description = models.TextField(blank=True, default="")
    price = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    duration = models.CharField(max_length=50, blank=True, default="")
    status = models.CharField(max_length=20, choices=SubjectStatus.choices, default=SubjectStatus.ACTIVE)
    icon = models.CharField(max_length=50, blank=True, default="BookOpen")

    class Meta:
        ordering = ["category", "code"]
        verbose_name = "Subject"
        verbose_name_plural = "Subjects"

    def __str__(self):
        return f"{self.code} - {self.title}"


class Book(BaseModel):
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name="books")
    title = models.CharField(max_length=255)
    format = models.CharField(max_length=50, default="PDF (upload)")
    file = models.FileField(upload_to="books/%Y/%m/", null=True, blank=True)
    file_name = models.CharField(max_length=255, blank=True, default="")
    file_size = models.CharField(max_length=50, blank=True, default="")
    pages = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["created_at"]
        verbose_name = "Book"
        verbose_name_plural = "Books"

    def __str__(self):
        return self.title


class Note(BaseModel):
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name="notes")
    title = models.CharField(max_length=255)
    read_time = models.CharField(max_length=50, default="15 min")
    content = models.TextField()
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "created_at"]
        verbose_name = "Note"
        verbose_name_plural = "Notes"

    def __str__(self):
        return self.title
