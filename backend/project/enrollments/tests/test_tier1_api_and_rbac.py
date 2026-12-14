from rest_framework import status

from project.enrollments.models import OrderStatus
from project.enrollments.tests.base import BaseEnrollmentsTestCase


class EnrollmentAPIAndRBACTestCase(BaseEnrollmentsTestCase):
    """Tier 1: REST API v1 contract, 3-column Grant Access matrix, certificates, provisioning, and RBAC."""

    def test_anonymous_and_inactive_requests_blocked_across_all_protected_endpoints(self):
        protected_get_urls = [
            self.bank_details_url,
            self.orders_url,
            self.my_orders_url,
            self.orders_summary_url,
            self.entitlements_url,
            self.my_entitlements_url,
            f"{self.check_access_url}?subject={self.course_sms.id}",
            self.access_matrix_url,
            self.audit_logs_url,
        ]
        for url in protected_get_urls:
            self.assertEqual(
                self.client.get(url).status_code,
                status.HTTP_401_UNAUTHORIZED,
                f"Expected 401 on anonymous GET {url}",
            )
        self.assertEqual(
            self.client.post(self.submit_wire_url, {}, format="json").status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

        # Inactive user gets 403 Forbidden
        self.client.force_authenticate(user=self.inactive_student)
        for url in protected_get_urls:
            self.assertEqual(
                self.client.get(url).status_code,
                status.HTTP_403_FORBIDDEN,
                f"Expected 403 on inactive GET {url}",
            )

    def test_strict_dual_role_rbac_boundaries_between_student_and_admin(self):
        # Student cannot access registrar matrix, grant, revoke, provision, or audit logs
        self.client.force_authenticate(user=self.student_one)
        self.assertEqual(self.client.get(self.access_matrix_url).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.get(self.audit_logs_url).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(
            self.client.post(self.grant_access_url, {}, format="json").status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.post(self.revoke_access_url, {}, format="json").status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.post(self.provision_student_url, {}, format="json").status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Student submits valid wire order
        wire_res = self.client.post(
            self.submit_wire_url,
            {
                "subject": str(self.course_sms.id),
                "payment_reference": "TRIN-ALE-1234",
                "remitting_bank": "HSBC UK",
            },
            format="json",
        )
        self.assertEqual(wire_res.status_code, status.HTTP_201_CREATED)
        order_id = wire_res.json()["id"]

        # Student cannot self-approve or reject their own order
        self.assertEqual(
            self.client.post(f"{self.orders_url}{order_id}/approve/", {}, format="json").status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.post(f"{self.orders_url}{order_id}/reject/", {}, format="json").status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Admin is forbidden from placing student purchase wire orders
        self.client.force_authenticate(user=self.admin_user)
        self.assertEqual(
            self.client.post(
                self.submit_wire_url,
                {"subject": str(self.course_sms.id), "payment_reference": "ADM-01"},
                format="json",
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_cross_student_order_and_entitlement_isolation_and_method_locks(self):
        self.client.force_authenticate(user=self.student_one)
        ord_res = self.client.post(
            self.submit_wire_url,
            {"subject": str(self.course_sms.id), "payment_reference": "TRIN-S1-9001"},
            format="json",
        )
        order_id = ord_res.json()["id"]

        self.client.force_authenticate(user=self.admin_user)
        grant_res = self.client.post(
            self.grant_access_url,
            {"subject": str(self.course_sms.id), "student_ids": [str(self.student_one.id)]},
            format="json",
        )
        ent_id = grant_res.json()["entitlement_ids"][0]

        # Student 2 sees 0 orders, 0 entitlements, and 404 on Student 1's order and entitlement IDs
        self.client.force_authenticate(user=self.student_two)
        self.assertEqual(self.client.get(self.orders_url).json()["count"], 0)
        self.assertEqual(self.client.get(self.my_orders_url).json()["count"], 0)
        self.assertEqual(self.client.get(self.entitlements_url).json()["count"], 0)
        self.assertEqual(
            self.client.get(f"{self.orders_url}{order_id}/").status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.client.get(f"{self.entitlements_url}{ent_id}/").status_code,
            status.HTTP_404_NOT_FOUND,
        )

        # Direct PUT / PATCH / DELETE on orders, entitlements, and audit-logs are 405 Method Not Allowed
        self.client.force_authenticate(user=self.admin_user)
        audit_id = self.client.get(self.audit_logs_url).json()["results"][0]["id"]
        for url in (
            f"{self.orders_url}{order_id}/",
            f"{self.entitlements_url}{ent_id}/",
            f"{self.audit_logs_url}{audit_id}/",
        ):
            self.assertEqual(
                self.client.patch(url, {}, format="json").status_code,
                status.HTTP_405_METHOD_NOT_ALLOWED,
            )
            self.assertEqual(
                self.client.delete(url).status_code,
                status.HTTP_405_METHOD_NOT_ALLOWED,
            )

    def test_full_end_to_end_wire_to_3_column_grant_matrix_certificate_and_revocation_flow(self):
        # 1. Student 1 fetches official EUR bank coordinates
        self.client.force_authenticate(user=self.student_one)
        bank_res = self.client.get(self.bank_details_url)
        self.assertEqual(bank_res.status_code, status.HTTP_200_OK)
        self.assertEqual(bank_res.json()["currency"], "EUR (€)")
        self.assertTrue(bank_res.json()["suggested_reference"].startswith("TRIN-ALE-"))

        # 2. Check access initially -> false, false
        chk_before = self.client.get(f"{self.check_access_url}?subject={self.course_sms.id}").json()
        self.assertFalse(chk_before["has_access"])
        self.assertFalse(chk_before["has_pending_order"])

        # 3. Student 1 submits wire transfer for SMS+HF (€349.00)
        wire_res = self.client.post(
            self.submit_wire_url,
            {
                "subject": str(self.course_sms.id),
                "payment_reference": "TRIN-ALE-7744",
                "remitting_bank": "Emirates NBD",
                "proof_notes": "EUR wire sent via aviation desk",
            },
            format="json",
        )
        self.assertEqual(wire_res.status_code, status.HTTP_201_CREATED)
        wire_data = wire_res.json()
        self.assertEqual(wire_data["status"], OrderStatus.PENDING_APPROVAL)
        self.assertEqual(wire_data["total_amount"], "349.00")
        self.assertIsNone(wire_data["certificate"])

        # Check access now shows pending wire order
        chk_pending = self.client.get(f"{self.check_access_url}?subject={self.course_sms.id}").json()
        self.assertFalse(chk_pending["has_access"])
        self.assertTrue(chk_pending["has_pending_order"])

        # 4. Admin opens 3-column Grant Access matrix for SMS+HF
        self.client.force_authenticate(user=self.admin_user)
        matrix_res = self.client.get(
            f"{self.access_matrix_url}?subject={self.course_sms.id}&category=courses"
        )
        self.assertEqual(matrix_res.status_code, status.HTTP_200_OK)
        matrix = matrix_res.json()

        # Column 1 filtered to courses only (2 courses)
        self.assertEqual(len(matrix["subjects"]), 2)
        self.assertEqual(matrix["selected_subject"]["code"], "EASA-SMS-HF")
        self.assertEqual(matrix["selected_subject"]["pending_orders_count"], 1)

        # Column 2 has both students; Student 1 (with pending wire) is prioritized at index 0!
        self.assertEqual(len(matrix["no_access_students"]), 2)
        top_candidate = matrix["no_access_students"][0]
        self.assertEqual(top_candidate["email"], self.student_one.email)
        self.assertTrue(top_candidate["has_pending_order"])
        self.assertEqual(top_candidate["pending_payment_reference"], "TRIN-ALE-7744")
        self.assertEqual(len(matrix["has_access_students"]), 0)

        # 5. Admin batch-grants access to BOTH Student 1 (with pending wire) and Student 2 (direct grant) via emails
        grant_res = self.client.post(
            self.grant_access_url,
            {
                "subject": str(self.course_sms.id),
                "student_emails": [self.student_one.email, self.student_two.email],
                "notes": "Verified Standard Chartered statement",
            },
            format="json",
        )
        self.assertEqual(grant_res.status_code, status.HTTP_200_OK)
        self.assertEqual(grant_res.json()["granted_count"], 2)
        self.assertEqual(grant_res.json()["reconciled_orders_count"], 1)

        # Matrix now shows 0 in Column 2 and 2 in Column 3!
        matrix_after = self.client.get(f"{self.access_matrix_url}?subject={self.course_sms.id}").json()
        self.assertEqual(len(matrix_after["no_access_students"]), 0)
        self.assertEqual(len(matrix_after["has_access_students"]), 2)

        # Revenue KPI summary shows €349.00 settled, €0.00 pending, 2 active entitlements
        summary = self.client.get(self.orders_summary_url).json()
        self.assertEqual(summary["settled_revenue_eur"], "349.00")
        self.assertEqual(summary["pending_revenue_eur"], "0.00")
        self.assertEqual(summary["completed_orders"], 1)
        self.assertEqual(summary["active_entitlements"], 2)

        # 6. Student 1 checks My Orders & My Entitlements -> COMPLETED with official Certificate payload
        self.client.force_authenticate(user=self.student_one)
        my_orders = self.client.get(self.my_orders_url).json()["results"]
        self.assertEqual(len(my_orders), 1)
        self.assertEqual(my_orders[0]["status"], OrderStatus.COMPLETED)
        cert = my_orders[0]["certificate"]
        self.assertIsNotNone(cert)
        self.assertTrue(cert["is_eligible"])
        self.assertTrue(cert["verification_ref"].startswith("TRIN-CERT-ORD-"))
        self.assertEqual(cert["place_of_birth_country"], "United Kingdom")

        my_ents = self.client.get(self.my_entitlements_url).json()
        self.assertEqual(len(my_ents), 1)
        self.assertEqual(my_ents[0]["subject_code"], "EASA-SMS-HF")

        # 7. Admin revokes Student 2's access -> Student 2 shifts back to Column 2
        self.client.force_authenticate(user=self.admin_user)
        rev_res = self.client.post(
            self.revoke_access_url,
            {
                "subject": str(self.course_sms.id),
                "student": str(self.student_two.id),
            },
            format="json",
        )
        self.assertEqual(rev_res.status_code, status.HTTP_200_OK)
        self.assertEqual(rev_res.json()["revoked_count"], 1)

        matrix_rev = self.client.get(f"{self.access_matrix_url}?subject={self.course_sms.id}").json()
        self.assertEqual(len(matrix_rev["no_access_students"]), 1)
        self.assertEqual(matrix_rev["no_access_students"][0]["email"], self.student_two.email)
        self.assertEqual(len(matrix_rev["has_access_students"]), 1)

    def test_manual_registrar_student_provisioning_with_birth_country_and_immediate_enrollment(self):
        """REQ-FUNC-018: Registrar provisions enterprise student account and unlocks initial subject in one step."""
        self.client.force_authenticate(user=self.admin_user)
        res = self.client.post(
            self.provision_student_url,
            {
                "email": "captain.ross@airline-ops.eu",
                "full_name": "Captain David Ross",
                "place_of_birth_country": "Ireland",
                "phone": "+353 1 555 0199",
                "initial_subject": str(self.course_fts.id),
            },
            format="json",
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        body = res.json()
        self.assertEqual(body["student"]["email"], "captain.ross@airline-ops.eu")
        self.assertEqual(body["student"]["place_of_birth_country"], "Ireland")
        self.assertEqual(body["student"]["role"], "STUDENT")
        self.assertIsNotNone(body["entitlement"])
        self.assertEqual(body["entitlement"]["subject_code"], "EASA-FTS-PH2")
        self.assertTrue(body["entitlement"]["is_active"])

        # Duplicate email provisioning is cleanly rejected with 400
        dup_res = self.client.post(
            self.provision_student_url,
            {
                "email": "CAPTAIN.ROSS@airline-ops.eu",
                "full_name": "Duplicate",
                "place_of_birth_country": "Ireland",
            },
            format="json",
        )
        self.assertEqual(dup_res.status_code, status.HTTP_400_BAD_REQUEST)
