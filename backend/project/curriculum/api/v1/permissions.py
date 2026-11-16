from rest_framework.permissions import SAFE_METHODS, BasePermission

from project.users.models import UserRole


class IsAdminOrAuthenticatedReadOnly(BasePermission):
    """
    Dual-role permission policy for Trinity Aviation Academy Curriculum domain:
    - SAFE_METHODS (GET, HEAD, OPTIONS): Granted to any authenticated, active user (Student or Admin).
    - Mutating methods (POST, PUT, PATCH, DELETE): Granted strictly to Administrators
      (UserRole.ADMIN, is_staff, or is_superuser). Non-admin students receive HTTP 403 Forbidden.
    - Unauthenticated (anonymous) requests return HTTP 401 Unauthorized across all methods.
    - Inactive accounts receive HTTP 403 Forbidden under authenticated sessions.
    """

    message = "Administrative privileges are required to perform write operations."

    def _is_admin(self, user) -> bool:
        """
        Check if user holds administrative privileges.
        Honors UserRole.ADMIN, is_superuser, and is_staff flags.
        """
        return bool(
            getattr(user, "role", None) == UserRole.ADMIN
            or getattr(user, "is_superuser", False)
            or getattr(user, "is_staff", False)
        )

    def has_permission(self, request, view) -> bool:
        user = getattr(request, "user", None)

        # 1. Reject unauthenticated / anonymous requests (DRF converts to 401)
        if not user or not user.is_authenticated:
            return False

        # 2. Reject inactive accounts (DRF converts to 403 under authenticated sessions)
        if not getattr(user, "is_active", True):
            return False

        # 3. Grant full CRUD access to administrators, superusers, and staff
        if self._is_admin(user):
            return True

        # 4. Restrict students and other authenticated users strictly to SAFE_METHODS
        return request.method in SAFE_METHODS

    def has_object_permission(self, request, view, obj) -> bool:
        """
        Enforce identical security policy at the object level for detail routes.
        """
        return self.has_permission(request, view)
