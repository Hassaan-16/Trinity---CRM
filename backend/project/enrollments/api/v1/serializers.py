import os
import uuid

from django.contrib.auth import get_user_model
from rest_framework import serializers

from project.curriculum.models import Subject
from project.enrollments.models import (
    CourseEntitlement,
    EntitlementAuditLog,
    Order,
    OrderStatus,
)

User = get_user_model()

ALLOWED_PROOF_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".webp"}
MAX_PROOF_FILE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB


class OrderSubjectSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = Subject
        fields = ["id", "code", "title", "category", "price", "duration"]
        read_only_fields = fields


class WireOrderSubmitSerializer(serializers.Serializer):
    """
    Validates candidate bank wire transfer submissions (single subject or multi-subject bundle).
    """

    subject = serializers.PrimaryKeyRelatedField(
        queryset=Subject.objects.all(),
        required=False,
        allow_null=False,
    )
    subjects = serializers.ListField(
        child=serializers.PrimaryKeyRelatedField(queryset=Subject.objects.all()),
        required=False,
        allow_empty=False,
    )
    payment_reference = serializers.CharField(max_length=120, required=True, allow_blank=False)
    remitting_bank = serializers.CharField(
        max_length=150, required=False, allow_blank=True, default=""
    )
    proof_notes = serializers.CharField(required=False, allow_blank=True, default="")
    proof_file = serializers.FileField(required=False, allow_null=True, default=None)

    def validate_payment_reference(self, value):
        cleaned = (value or "").strip()
        if not cleaned:
            raise serializers.ValidationError("Bank wire payment reference cannot be blank.")
        return cleaned

    def validate_proof_file(self, value):
        if value is None:
            return None
        ext = os.path.splitext(getattr(value, "name", "") or "")[1].lower()
        if ext not in ALLOWED_PROOF_EXTENSIONS:
            raise serializers.ValidationError(
                f"Unsupported proof file format '{ext or 'unknown'}'. "
                f"Allowed formats: {', '.join(sorted(ALLOWED_PROOF_EXTENSIONS))}."
            )
        size = getattr(value, "size", 0) or 0
        if size > MAX_PROOF_FILE_SIZE_BYTES:
            raise serializers.ValidationError("Wire proof file size cannot exceed 10 MB.")
        return value

    def validate(self, attrs):
        single = attrs.get("subject")
        multiple = attrs.get("subjects")
        if single is None and not multiple:
            raise serializers.ValidationError(
                {"subjects": ["Provide either 'subject' or 'subjects' to submit a wire order."]}
            )

        combined = []
        if single is not None:
            combined.append(single)
        if multiple:
            combined.extend(multiple)

        seen = set()
        deduped = []
        for subj in combined:
            if subj.id not in seen:
                seen.add(subj.id)
                deduped.append(subj)

        attrs["resolved_subjects"] = deduped
        return attrs


class OrderSerializer(serializers.ModelSerializer):
    """
    Order representation denominated in EUR (€), including nested subject metadata and
    official Certificate of Completion verification payload once status is COMPLETED.
    Strictly excludes any recertification attributes.
    """

    student_name = serializers.CharField(source="student.full_name", read_only=True)
    student_email = serializers.EmailField(source="student.email", read_only=True)
    subjects_detail = OrderSubjectSummarySerializer(source="subjects", many=True, read_only=True)
    subject_ids = serializers.SerializerMethodField(read_only=True)
    subject_codes = serializers.SerializerMethodField(read_only=True)
    subject_titles = serializers.SerializerMethodField(read_only=True)
    proof_file_name = serializers.SerializerMethodField(read_only=True)
    reviewed_by_email = serializers.SerializerMethodField(read_only=True)
    certificate = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = Order
        fields = [
            "id",
            "order_number",
            "student",
            "student_name",
            "student_email",
            "subject_ids",
            "subject_codes",
            "subject_titles",
            "subjects_detail",
            "total_amount",
            "currency",
            "status",
            "payment_reference",
            "remitting_bank",
            "proof_notes",
            "proof_file_name",
            "reviewed_by",
            "reviewed_by_email",
            "reviewed_at",
            "rejection_reason",
            "certificate",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def _ordered_subjects(self, obj):
        return list(obj.subjects.all())

    def get_subject_ids(self, obj) -> list[str]:
        return [str(s.id) for s in self._ordered_subjects(obj)]

    def get_subject_codes(self, obj) -> list[str]:
        return [s.code for s in self._ordered_subjects(obj)]

    def get_subject_titles(self, obj) -> list[str]:
        return [s.title for s in self._ordered_subjects(obj)]

    def get_proof_file_name(self, obj) -> str:
        if obj.proof_file and getattr(obj.proof_file, "name", ""):
            return os.path.basename(obj.proof_file.name)
        return ""

    def get_reviewed_by_email(self, obj) -> str | None:
        return obj.reviewed_by.email if obj.reviewed_by else None

    def get_certificate(self, obj) -> dict | None:
        if obj.status != OrderStatus.COMPLETED:
            return None
        issued_ts = obj.reviewed_at or obj.updated_at or obj.created_at
        subjects = self._ordered_subjects(obj)
        return {
            "is_eligible": True,
            "verification_ref": f"TRIN-CERT-{obj.order_number}",
            "academy_name": "Trinity Aviation Academy",
            "student_name": obj.student.full_name,
            "student_email": obj.student.email,
            "place_of_birth_country": obj.student.place_of_birth_country,
            "subject_codes": [s.code for s in subjects],
            "subject_titles": [s.title for s in subjects],
            "issued_date": issued_ts.date().isoformat() if issued_ts else None,
            "easa_compliance": "Part-145 / Part-66 Standard",
        }


class OrderApproveInputSerializer(serializers.Serializer):
    notes = serializers.CharField(required=False, allow_blank=True, default="")


class OrderRejectInputSerializer(serializers.Serializer):
    rejection_reason = serializers.CharField(required=False, allow_blank=True, default="")


class GrantRevokeAccessInputSerializer(serializers.Serializer):
    """
    Flexible administrative input serializer for batch granting or revoking entitlements.
    Accepts student_ids (UUID list), student_emails (email list), or singular student (UUID or email).
    """

    subject = serializers.PrimaryKeyRelatedField(queryset=Subject.objects.all())
    student = serializers.CharField(required=False, allow_blank=False)
    student_ids = serializers.ListField(
        child=serializers.UUIDField(),
        required=False,
        allow_empty=False,
    )
    student_emails = serializers.ListField(
        child=serializers.EmailField(),
        required=False,
        allow_empty=False,
    )
    notes = serializers.CharField(required=False, allow_blank=True, default="")

    def validate(self, attrs):
        raw_single = attrs.get("student")
        id_list = list(attrs.get("student_ids") or [])
        email_list = [e.strip().lower() for e in (attrs.get("student_emails") or [])]

        if raw_single:
            token = raw_single.strip()
            if "@" in token:
                email_list.append(token.lower())
            else:
                try:
                    id_list.append(uuid.UUID(token))
                except ValueError:
                    raise serializers.ValidationError(
                        {"student": [f"'{token}' is neither a valid UUID nor a valid email address."]}
                    )

        if not id_list and not email_list:
            raise serializers.ValidationError(
                {"student_ids": ["Provide 'student_ids', 'student_emails', or 'student'."]}
            )

        resolved_users = []
        seen_ids = set()

        if id_list:
            users_by_id = {u.id: u for u in User.objects.filter(id__in=id_list)}
            missing_ids = [str(uid) for uid in id_list if uid not in users_by_id]
            if missing_ids:
                raise serializers.ValidationError(
                    {"student_ids": [f"Unknown student ID(s): {', '.join(missing_ids)}."]}
                )
            for uid in id_list:
                u = users_by_id[uid]
                if u.id not in seen_ids:
                    seen_ids.add(u.id)
                    resolved_users.append(u)

        for email in email_list:
            u = User.objects.filter(email__iexact=email).first()
            if not u:
                raise serializers.ValidationError(
                    {"student_emails": [f"Unknown student email: '{email}'."]}
                )
            if u.id not in seen_ids:
                seen_ids.add(u.id)
                resolved_users.append(u)

        attrs["resolved_students"] = resolved_users
        return attrs


class ProvisionStudentInputSerializer(serializers.Serializer):
    """Registrar manual student provisioning & immediate enrollment input (REQ-FUNC-018)."""

    email = serializers.EmailField(required=True)
    full_name = serializers.CharField(max_length=255, required=True, allow_blank=False)
    place_of_birth_country = serializers.CharField(
        max_length=100, required=True, allow_blank=False
    )
    phone = serializers.CharField(max_length=30, required=False, allow_blank=True, default="")
    password = serializers.CharField(
        write_only=True, required=False, allow_blank=True, default=""
    )
    initial_subject = serializers.PrimaryKeyRelatedField(
        queryset=Subject.objects.all(),
        required=False,
        allow_null=True,
        default=None,
    )

    def validate_full_name(self, value):
        cleaned = (value or "").strip()
        if not cleaned:
            raise serializers.ValidationError("Full name cannot be blank.")
        return cleaned

    def validate_place_of_birth_country(self, value):
        cleaned = (value or "").strip()
        if not cleaned:
            raise serializers.ValidationError("Place of birth country cannot be blank.")
        return cleaned


class CourseEntitlementSerializer(serializers.ModelSerializer):
    """
    CourseEntitlement representation strictly free of recertification attributes.
    """

    student_name = serializers.CharField(source="student.full_name", read_only=True)
    student_email = serializers.EmailField(source="student.email", read_only=True)
    subject_code = serializers.CharField(source="subject.code", read_only=True)
    subject_title = serializers.CharField(source="subject.title", read_only=True)
    subject_category = serializers.CharField(source="subject.category", read_only=True)
    order_number = serializers.SerializerMethodField(read_only=True)
    payment_reference = serializers.SerializerMethodField(read_only=True)
    granted_by_email = serializers.SerializerMethodField(read_only=True)
    revoked_by_email = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = CourseEntitlement
        fields = [
            "id",
            "student",
            "student_name",
            "student_email",
            "subject",
            "subject_code",
            "subject_title",
            "subject_category",
            "is_active",
            "source_order",
            "order_number",
            "payment_reference",
            "granted_by",
            "granted_by_email",
            "granted_at",
            "revoked_by",
            "revoked_by_email",
            "revoked_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_order_number(self, obj) -> str | None:
        return obj.source_order.order_number if obj.source_order else None

    def get_payment_reference(self, obj) -> str:
        return obj.source_order.payment_reference if obj.source_order else ""

    def get_granted_by_email(self, obj) -> str | None:
        return obj.granted_by.email if obj.granted_by else None

    def get_revoked_by_email(self, obj) -> str | None:
        return obj.revoked_by.email if obj.revoked_by else None


class EntitlementAuditLogSerializer(serializers.ModelSerializer):
    """Read-only serializer for immutable financial entitlement audit logs (REQ-OBS-002)."""

    order_number = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = EntitlementAuditLog
        fields = [
            "id",
            "action",
            "admin",
            "admin_email",
            "student",
            "student_email",
            "subject",
            "subject_code",
            "order",
            "order_number",
            "payment_reference",
            "notes",
            "created_at",
        ]
        read_only_fields = fields

    def get_order_number(self, obj) -> str | None:
        return obj.order.order_number if obj.order else None
