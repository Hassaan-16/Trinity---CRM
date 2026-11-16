from decimal import Decimal
from rest_framework import status

from project.curriculum.models import Book, Note, Subject, SubjectCategory, SubjectStatus
from project.curriculum.tests.base import BaseCurriculumTestCase


class CurriculumTier1RBACPermissionsTestCase(BaseCurriculumTestCase):
    """Dual-role security matrix on /api/v1/curriculum/ endpoints per R3."""

    def test_authenticated_student_read_catalog_allowed(self):
        """Authenticated student read is granted (200 OK) across subjects, books, and notes."""
        subject = self.create_sample_subject()
        book = self.create_sample_book(subject)
        note = self.create_sample_note(subject)

        self.client.force_authenticate(user=self.student_user)

        for url in [
            self.subjects_url,
            f"{self.subjects_url}{subject.id}/",
            self.books_url,
            f"{self.books_url}{book.id}/",
            self.notes_url,
            f"{self.notes_url}{note.id}/",
        ]:
            response = self.client.get(url)
            self.assertEqual(response.status_code, status.HTTP_200_OK, f"Failed GET for student on {url}")

    def test_authenticated_student_write_rejected_with_403(self):
        """Authenticated student write attempts are rejected with HTTP 403 Forbidden."""
        subject = self.create_sample_subject()
        book = self.create_sample_book(subject)
        note = self.create_sample_note(subject)

        self.client.force_authenticate(user=self.student_user)

        # 1. Subject mutations
        res_post_subj = self.client.post(self.subjects_url, {"code": "HACK-01", "title": "Unauthorized"}, format="json")
        self.assertEqual(res_post_subj.status_code, status.HTTP_403_FORBIDDEN)

        res_put_subj = self.client.put(f"{self.subjects_url}{subject.id}/", {"code": subject.code, "title": "Tampered"}, format="json")
        self.assertEqual(res_put_subj.status_code, status.HTTP_403_FORBIDDEN)

        res_patch_subj = self.client.patch(f"{self.subjects_url}{subject.id}/", {"price": "10.00"}, format="json")
        self.assertEqual(res_patch_subj.status_code, status.HTTP_403_FORBIDDEN)

        res_del_subj = self.client.delete(f"{self.subjects_url}{subject.id}/")
        self.assertEqual(res_del_subj.status_code, status.HTTP_403_FORBIDDEN)

        # 2. Book mutations
        res_post_book = self.client.post(self.books_url, {"subject": str(subject.id), "title": "Hack Manual"}, format="json")
        self.assertEqual(res_post_book.status_code, status.HTTP_403_FORBIDDEN)

        res_del_book = self.client.delete(f"{self.books_url}{book.id}/")
        self.assertEqual(res_del_book.status_code, status.HTTP_403_FORBIDDEN)

        # 3. Note mutations
        res_post_note = self.client.post(self.notes_url, {"subject": str(subject.id), "title": "Hack Note", "content": "Bad"}, format="json")
        self.assertEqual(res_post_note.status_code, status.HTTP_403_FORBIDDEN)

        res_del_note = self.client.delete(f"{self.notes_url}{note.id}/")
        self.assertEqual(res_del_note.status_code, status.HTTP_403_FORBIDDEN)

    def test_unauthenticated_anonymous_read_rejected_with_401(self):
        """Unauthenticated anonymous read attempts are rejected with HTTP 401 Unauthorized."""
        subject = self.create_sample_subject()
        book = self.create_sample_book(subject)
        note = self.create_sample_note(subject)

        self.client.force_authenticate(user=None)

        for url in [
            self.subjects_url,
            f"{self.subjects_url}{subject.id}/",
            self.books_url,
            f"{self.books_url}{book.id}/",
            self.notes_url,
            f"{self.notes_url}{note.id}/",
        ]:
            response = self.client.get(url)
            self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED, f"Anonymous should receive 401 on {url}")

    def test_unauthenticated_anonymous_write_rejected_with_401(self):
        """Unauthenticated anonymous write attempts return HTTP 401 Unauthorized."""
        self.client.force_authenticate(user=None)
        res = self.client.post(self.subjects_url, {"code": "ANON-01", "title": "Anon Course"}, format="json")
        self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_admin_full_crud_lifecycle_subject(self):
        """Administrator performs full CRUD lifecycle on Subject."""
        self.client.force_authenticate(user=self.admin_user)

        # 1. CREATE
        payload = {
            "code": "TEST-ADMIN-CRUD",
            "title": "Avionics Initial",
            "category": "course",
            "subcategory": "EASA PART-145 & PART-M",
            "price": "300.00",
            "duration": "20 Hours",
            "status": "Active",
            "icon": "Radio",
        }
        create_res = self.client.post(self.subjects_url, payload, format="json")
        self.assertEqual(create_res.status_code, status.HTTP_201_CREATED)
        subject_id = create_res.data["id"]

        # 2. RETRIEVE
        detail_res = self.client.get(f"{self.subjects_url}{subject_id}/")
        self.assertEqual(detail_res.status_code, status.HTTP_200_OK)
        self.assertEqual(detail_res.data["code"], "TEST-ADMIN-CRUD")

        # 3. PATCH
        patch_res = self.client.patch(f"{self.subjects_url}{subject_id}/", {"price": "350.00"}, format="json")
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)
        self.assertEqual(patch_res.data["price"], "350.00")

        # 4. DELETE
        delete_res = self.client.delete(f"{self.subjects_url}{subject_id}/")
        self.assertEqual(delete_res.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Subject.objects.filter(id=subject_id).exists())

    def test_admin_full_crud_lifecycle_note(self):
        """Administrator can create, update, and delete study notes."""
        subject = self.create_sample_subject()
        self.client.force_authenticate(user=self.admin_user)

        # 1. CREATE
        note_payload = {
            "subject": str(subject.id),
            "title": "Bernoulli Principle Summary",
            "read_time": "12 min",
            "content": "Static and dynamic pressure mechanics in fluid airflow.",
            "order": 1,
        }
        res = self.client.post(self.notes_url, note_payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        note_id = res.data["id"]

        # 2. PATCH
        patch_res = self.client.patch(f"{self.notes_url}{note_id}/", {"read_time": "10 min"}, format="json")
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)
        self.assertEqual(patch_res.data["read_time"], "10 min")

        # 3. DELETE
        del_res = self.client.delete(f"{self.notes_url}{note_id}/")
        self.assertEqual(del_res.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Note.objects.filter(id=note_id).exists())

    def test_admin_full_crud_lifecycle_book(self):
        """Administrator can create, update, and delete books."""
        subject = self.create_sample_subject()
        self.client.force_authenticate(user=self.admin_user)

        # 1. CREATE
        book_payload = {
            "subject": str(subject.id),
            "title": "Maintenance Safety Manual",
            "format": "PDF (upload)",
            "file_name": "safety_manual.pdf",
            "file_size": "10.0 MB",
            "pages": 150,
        }
        res = self.client.post(self.books_url, book_payload, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        book_id = res.data["id"]

        # 2. PATCH
        patch_res = self.client.patch(f"{self.books_url}{book_id}/", {"title": "Updated Safety Manual"}, format="json")
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)
        self.assertEqual(patch_res.data["title"], "Updated Safety Manual")

        # 3. DELETE
        del_res = self.client.delete(f"{self.books_url}{book_id}/")
        self.assertEqual(del_res.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Book.objects.filter(id=book_id).exists())
