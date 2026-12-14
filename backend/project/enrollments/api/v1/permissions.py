from rest_framework.permissions import BasePermission

from project.users.models import UserRole


def is_admin_user(user) -> bool:
    """Return True if the authenticated active user holds administrative privileges."""
    if not user or not getattr(user, "is_authenticated", False):
        return False
    if not getattr(user, "is_active", True):
        return False
    return bool(
        getattr(user, "role", None) == UserRole.ADMIN
        or getattr(user, "is_superuser", False)
        or getattr(user, "is_staff", False)
    )


class IsAdminOnly(BasePermission):
    """Restricts access strictly to active Administrators / Registrars."""

    message = "Administrative privileges are required for this enrollment operation."

    def has_permission(self, request, view) -> bool:
        return is_admin_user(getattr(request, "user", None))

    def has_object_permission(self, request, view, obj) -> bool:
        return self.has_permission(request, view)


class IsAuthenticatedActiveUser(BasePermission):
    """Grants access to any authenticated, active account (Student or Admin)."""

    message = "An active authenticated account is required."

    def has_permission(self, request, view) -> bool:
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            return False
        return bool(getattr(user, "is_active", True))

    def has_object_permission(self, request, view, obj) -> bool:
        return self.has_permission(request, view)


class IsStudentOnly(BasePermission):
    """Restricts candidate wire purchase submission strictly to active STUDENT accounts."""

    message = "Only active student accounts may submit tuition enrollment wire orders."

    def has_permission(self, request, view) -> bool:
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            return False
        if not getattr(user, "is_active", True):
            return False
        return getattr(user, "role", None) == UserRole.STUDENT and not is_admin_user(user)

    def has_object_permission(self, request, view, obj) -> bool:
        return self.has_permission(request, view)
