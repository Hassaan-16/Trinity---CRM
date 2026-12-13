from rest_framework.permissions import SAFE_METHODS, BasePermission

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
    """
    Restricts access strictly to active Administrators (UserRole.ADMIN, is_staff, is_superuser).
    Used on master Question Bank endpoints so students can never query raw questions or answer keys.
    """

    message = "Administrative privileges are required to access the question bank."

    def has_permission(self, request, view) -> bool:
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            return False
        if not getattr(user, "is_active", True):
            return False
        return is_admin_user(user)

    def has_object_permission(self, request, view, obj) -> bool:
        return self.has_permission(request, view)


class IsAdminOrAuthenticatedReadOnly(BasePermission):
    """
    Dual-role permission policy for Quiz metadata endpoints:
    - SAFE_METHODS (GET, HEAD, OPTIONS): Any authenticated active user (Student or Admin).
    - Mutating methods (POST, PUT, PATCH, DELETE): Strictly Administrators.
    """

    message = "Administrative privileges are required to modify quizzes."

    def has_permission(self, request, view) -> bool:
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            return False
        if not getattr(user, "is_active", True):
            return False
        if is_admin_user(user):
            return True
        return request.method in SAFE_METHODS

    def has_object_permission(self, request, view, obj) -> bool:
        return self.has_permission(request, view)


class IsAuthenticatedActiveUser(BasePermission):
    """
    Grants access to any authenticated, active account (Student or Admin).
    Inactive accounts receive 403 Forbidden; anonymous requests receive 401 Unauthorized.
    """

    message = "An active authenticated account is required."

    def has_permission(self, request, view) -> bool:
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            return False
        return bool(getattr(user, "is_active", True))

    def has_object_permission(self, request, view, obj) -> bool:
        return self.has_permission(request, view)
