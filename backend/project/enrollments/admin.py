from django.contrib import admin

from project.enrollments.models import CourseEntitlement, EntitlementAuditLog, Order


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = [
        "order_number",
        "student",
        "total_amount",
        "currency",
        "status",
        "payment_reference",
        "remitting_bank",
        "reviewed_by",
        "created_at",
    ]
    list_filter = ["status", "currency", "created_at"]
    search_fields = [
        "order_number",
        "payment_reference",
        "remitting_bank",
        "student__email",
        "student__full_name",
        "subjects__code",
        "subjects__title",
    ]
    filter_horizontal = ["subjects"]
    readonly_fields = ["order_number", "created_at", "updated_at", "reviewed_at"]
    ordering = ["-created_at"]


@admin.register(CourseEntitlement)
class CourseEntitlementAdmin(admin.ModelAdmin):
    list_display = [
        "student",
        "subject",
        "is_active",
        "source_order",
        "granted_by",
        "granted_at",
        "revoked_by",
        "revoked_at",
    ]
    list_filter = ["is_active", "subject__category", "granted_at"]
    search_fields = [
        "student__email",
        "student__full_name",
        "subject__code",
        "subject__title",
    ]
    readonly_fields = ["created_at", "updated_at"]
    ordering = ["-granted_at"]


@admin.register(EntitlementAuditLog)
class EntitlementAuditLogAdmin(admin.ModelAdmin):
    """Immutable financial entitlement audit ledger (REQ-OBS-002)."""

    list_display = [
        "action",
        "student_email",
        "subject_code",
        "payment_reference",
        "admin_email",
        "created_at",
    ]
    list_filter = ["action", "created_at"]
    search_fields = [
        "student_email",
        "admin_email",
        "subject_code",
        "payment_reference",
        "notes",
    ]
    readonly_fields = [
        "action",
        "admin",
        "admin_email",
        "student",
        "student_email",
        "subject",
        "subject_code",
        "order",
        "payment_reference",
        "notes",
        "created_at",
        "updated_at",
    ]
    ordering = ["-created_at"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return bool(request and getattr(request.user, "is_superuser", False))
