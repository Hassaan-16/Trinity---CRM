from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    AccessMatrixView,
    BankDetailsView,
    CheckSubjectAccessView,
    CourseEntitlementViewSet,
    EnrollmentsRootView,
    EntitlementAuditLogViewSet,
    GrantAccessView,
    MyEntitlementsView,
    OrderViewSet,
    ProvisionStudentView,
    RevokeAccessView,
)

router = DefaultRouter()
router.register(r"orders", OrderViewSet, basename="order")
router.register(r"entitlements", CourseEntitlementViewSet, basename="course-entitlement")
router.register(r"audit-logs", EntitlementAuditLogViewSet, basename="entitlement-audit-log")

urlpatterns = [
    path("", EnrollmentsRootView.as_view(), name="enrollments-root"),
    path("bank-details/", BankDetailsView.as_view(), name="enrollments-bank-details"),
    path("my-entitlements/", MyEntitlementsView.as_view(), name="enrollments-my-entitlements"),
    path("check-access/", CheckSubjectAccessView.as_view(), name="enrollments-check-access"),
    path("access-matrix/", AccessMatrixView.as_view(), name="enrollments-access-matrix"),
    path("grant-access/", GrantAccessView.as_view(), name="enrollments-grant-access"),
    path("revoke-access/", RevokeAccessView.as_view(), name="enrollments-revoke-access"),
    path(
        "provision-student/",
        ProvisionStudentView.as_view(),
        name="enrollments-provision-student",
    ),
    path("", include(router.urls)),
]
