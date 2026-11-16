"""
Adversarial stress testing suite for Milestone 3 curriculum database seeding.
Evaluates:
1. Strict idempotency under repeated rapid invocations.
2. Zero file leakage across repeated seeding runs.
3. Multi-stage atomic transactional rollbacks (zero orphan subjects/books/notes).
4. Rollback integrity with pre-existing data under --clear failures.
5. Absolute recertification decontamination across all seeded models.
6. Self-healing resilience against tampered or missing file attachments.
"""

import os
import shutil
from decimal import Decimal
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from django.core.exceptions import FieldError
from django.core.management import call_command
from django.db.models import Count

from project.curriculum.models import (
    Book,
    Note,
    Subject,
    SubjectCategory,
    SubjectStatus,
)
from project.curriculum.tests.base import BaseCurriculumTestCase


class AdversarialSeedStressTestCase(BaseCurriculumTestCase):
    """Rigorous empirical stress harness for seed_curriculum management command."""

    def tearDown(self):
        # Purge files inside temp_media between test runs to maintain strict disk isolation
        if hasattr(self, "temp_media") and os.path.exists(self.temp_media):
            for item in os.listdir(self.temp_media):
                item_path = os.path.join(self.temp_media, item)
                if os.path.isdir(item_path):
                    shutil.rmtree(item_path, ignore_errors=True)
                else:
                    try:
                        os.remove(item_path)
                    except OSError:
                        pass
        super().tearDown()

    def test_consecutive_seeding_strict_idempotency_counts_and_uniqueness(self):
        """Stress: Run seed_curriculum 5 consecutive times; assert invariant counts and zero duplicates."""
        for run_idx in range(1, 6):
            out = StringIO()
            call_command("seed_curriculum", stdout=out)

            self.assertEqual(
                Subject.objects.count(),
                24,
                f"Run {run_idx}: Subject count drifted from 24 to {Subject.objects.count()}",
            )
            self.assertEqual(
                Subject.objects.filter(category=SubjectCategory.COURSE).count(),
                6,
                f"Run {run_idx}: Course count drifted from 6 to {Subject.objects.filter(category=SubjectCategory.COURSE).count()}",
            )
            self.assertEqual(
                Subject.objects.filter(category=SubjectCategory.MODULE).count(),
                18,
                f"Run {run_idx}: Module count drifted from 18 to {Subject.objects.filter(category=SubjectCategory.MODULE).count()}",
            )
            self.assertEqual(
                Book.objects.count(),
                25,
                f"Run {run_idx}: Book count drifted from 25 to {Book.objects.count()}",
            )
            self.assertEqual(
                Note.objects.count(),
                25,
                f"Run {run_idx}: Note count drifted from 25 to {Note.objects.count()}",
            )

            # Uniqueness verification
            duplicate_codes = Subject.objects.values("code").annotate(c=Count("code")).filter(c__gt=1)
            self.assertEqual(
                duplicate_codes.count(),
                0,
                f"Run {run_idx}: Found duplicate subject codes: {list(duplicate_codes)}",
            )

            duplicate_books = Book.objects.values("subject", "title").annotate(c=Count("id")).filter(c__gt=1)
            self.assertEqual(
                duplicate_books.count(),
                0,
                f"Run {run_idx}: Found duplicate books per subject: {list(duplicate_books)}",
            )

            duplicate_notes = Note.objects.values("subject", "title").annotate(c=Count("id")).filter(c__gt=1)
            self.assertEqual(
                duplicate_notes.count(),
                0,
                f"Run {run_idx}: Found duplicate notes per subject: {list(duplicate_notes)}",
            )

    def test_file_stub_integrity_and_disk_file_leak_prevention(self):
        """Stress: Check synthetic file stubs and verify no disk file leakage across multiple seed executions."""
        media_path = Path(self.temp_media)

        # Initial seed execution
        call_command("seed_curriculum", stdout=StringIO())

        files_after_seed_1 = list(media_path.rglob("*.pdf"))
        self.assertEqual(
            len(files_after_seed_1),
            25,
            f"Expected exactly 25 PDF files created on disk, found {len(files_after_seed_1)}",
        )

        # Inspect all created files on disk and via model
        for book in Book.objects.all():
            self.assertTrue(book.file, f"Book {book.title} has no file attached")
            self.assertTrue(Path(book.file.path).exists(), f"Book file {book.file.path} does not exist on disk")
            self.assertGreater(book.file.size, 0, f"Book file {book.file.name} is empty (0 bytes)")
            with book.file.open("rb") as f:
                header = f.read(8)
                self.assertTrue(
                    header.startswith(b"%PDF-1.4"),
                    f"Book file {book.file.name} does not start with %PDF-1.4 header: {header}",
                )

        # Second seed execution: must NOT duplicate files on disk
        call_command("seed_curriculum", stdout=StringIO())
        files_after_seed_2 = list(media_path.rglob("*.pdf"))
        self.assertEqual(
            len(files_after_seed_2),
            25,
            f"File leakage detected! Expected 25 PDF files on disk after 2nd run, found {len(files_after_seed_2)}",
        )

        # Third seed execution: must remain exactly 25
        call_command("seed_curriculum", stdout=StringIO())
        files_after_seed_3 = list(media_path.rglob("*.pdf"))
        self.assertEqual(
            len(files_after_seed_3),
            25,
            f"File leakage detected! Expected 25 PDF files on disk after 3rd run, found {len(files_after_seed_3)}",
        )

    def test_transactional_rollback_on_failure_early_stage_subjects(self):
        """Stress: Exception during early-stage subject creation triggers total atomic rollback (0 orphans)."""
        call_count = 0
        real_update_or_create = Subject.objects.update_or_create

        def failing_subject_update_or_create(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count >= 5:
                raise RuntimeError("Simulated Database I/O Crash on 5th Subject")
            return real_update_or_create(*args, **kwargs)

        with patch.object(Subject.objects, "update_or_create", side_effect=failing_subject_update_or_create):
            with self.assertRaises(RuntimeError):
                call_command("seed_curriculum", stdout=StringIO())

        self.assertEqual(Subject.objects.count(), 0, "Subject rollback failed; orphaned subjects detected")
        self.assertEqual(Book.objects.count(), 0, "Book rollback failed; orphaned books detected")
        self.assertEqual(Note.objects.count(), 0, "Note rollback failed; orphaned notes detected")

    def test_transactional_rollback_on_failure_middle_stage_books(self):
        """Stress: Exception during middle-stage book creation triggers total atomic rollback (0 orphans)."""
        call_count = 0
        real_book_uoc = Book.objects.update_or_create

        def failing_book_update_or_create(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count >= 12:
                raise RuntimeError("Simulated Media Storage Failure on 12th Book")
            return real_book_uoc(*args, **kwargs)

        with patch.object(Book.objects, "update_or_create", side_effect=failing_book_update_or_create):
            with self.assertRaises(RuntimeError):
                call_command("seed_curriculum", stdout=StringIO())

        self.assertEqual(Subject.objects.count(), 0, "Atomic rollback failed: orphaned subjects left behind")
        self.assertEqual(Book.objects.count(), 0, "Atomic rollback failed: orphaned books left behind")
        self.assertEqual(Note.objects.count(), 0, "Atomic rollback failed: orphaned notes left behind")

    def test_transactional_rollback_on_failure_late_stage_notes(self):
        """Stress: Exception on the final note creation triggers total atomic rollback (0 orphans)."""
        call_count = 0
        real_note_uoc = Note.objects.update_or_create

        def failing_note_update_or_create(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count >= 24:
                raise RuntimeError("Simulated DB Crash on 24th Note")
            return real_note_uoc(*args, **kwargs)

        with patch.object(Note.objects, "update_or_create", side_effect=failing_note_update_or_create):
            with self.assertRaises(RuntimeError):
                call_command("seed_curriculum", stdout=StringIO())

        self.assertEqual(Subject.objects.count(), 0, "Atomic rollback failed: orphaned subjects left behind")
        self.assertEqual(Book.objects.count(), 0, "Atomic rollback failed: orphaned books left behind")
        self.assertEqual(Note.objects.count(), 0, "Atomic rollback failed: orphaned notes left behind")

    def test_transactional_rollback_with_clear_flag_preserves_preexisting_data(self):
        """Stress: With --clear, if seeding fails midway, atomic transaction restores pre-existing records."""
        pre_sub = Subject.objects.create(
            code="LEGACY-PRE-01",
            title="Preexisting Course",
            category=SubjectCategory.COURSE,
            price=Decimal("150.00"),
        )
        pre_book = Book.objects.create(
            subject=pre_sub,
            title="Preexisting Manual",
            format="PDF (upload)",
            file_name="legacy.pdf",
            pages=50,
        )
        pre_note = Note.objects.create(
            subject=pre_sub,
            title="Preexisting Note",
            read_time="10 min",
            content="Legacy notes content",
            order=1,
        )

        self.assertEqual(Subject.objects.count(), 1)
        self.assertEqual(Book.objects.count(), 1)
        self.assertEqual(Note.objects.count(), 1)

        # Inject failure during book update_or_create
        with patch.object(Book.objects, "update_or_create", side_effect=RuntimeError("Simulated Fail After Clear")):
            with self.assertRaises(RuntimeError):
                call_command("seed_curriculum", clear=True, stdout=StringIO())

        # Verify pre-existing data was NOT destroyed due to atomic rollback
        self.assertEqual(Subject.objects.count(), 1, "Pre-existing subject was destroyed despite rollback")
        self.assertEqual(Book.objects.count(), 1, "Pre-existing book was destroyed despite rollback")
        self.assertEqual(Note.objects.count(), 1, "Pre-existing note was destroyed despite rollback")
        self.assertTrue(Subject.objects.filter(code="LEGACY-PRE-01").exists())

    def test_all_seeded_subjects_contract_and_decontamination(self):
        """Stress: All 24 subjects must have Active status, price > 0, valid fields, and 0 recert attributes."""
        call_command("seed_curriculum", stdout=StringIO())

        self.assertEqual(Subject.objects.count(), 24)

        for sub in Subject.objects.all():
            # Contract checks
            self.assertEqual(sub.status, SubjectStatus.ACTIVE, f"Subject {sub.code} status is not Active")
            self.assertGreater(sub.price, Decimal("0.00"), f"Subject {sub.code} price <= 0")
            self.assertIn(sub.category, [SubjectCategory.COURSE, SubjectCategory.MODULE])
            self.assertTrue(len(sub.code) > 0)
            self.assertTrue(len(sub.title) > 0)
            self.assertTrue(len(sub.description) > 0)
            self.assertTrue(len(sub.duration) > 0)
            self.assertTrue(len(sub.subcategory) > 0)
            self.assertTrue(len(sub.icon) > 0)

            # Recertification decontamination checks
            self.assertFalse(hasattr(sub, "last_certified"), f"Subject {sub.code} has last_certified")
            self.assertFalse(hasattr(sub, "recertification_interval_months"), f"Subject {sub.code} has recert_interval")
            self.assertFalse(hasattr(sub, "recertification_status"), f"Subject {sub.code} has recert_status")
            self.assertFalse(hasattr(sub, "recert_badge"), f"Subject {sub.code} has recert_badge")

        # Introspect model metadata
        field_names = [f.name for f in Subject._meta.get_fields()]
        for fn in field_names:
            self.assertNotIn("recert", fn.lower())
            self.assertNotIn("certified", fn.lower())

        # Query filter negative tests
        with self.assertRaises(FieldError):
            Subject.objects.filter(last_certified__isnull=False)

        with self.assertRaises(FieldError):
            Subject.objects.filter(recertification_interval_months__isnull=False)

    def test_self_healing_resilience_missing_book_file(self):
        """Stress: If a book record exists in DB with file=None, re-seeding heals it with a synthetic file stub."""
        call_command("seed_curriculum", stdout=StringIO())

        target_book = Book.objects.first()
        self.assertIsNotNone(target_book)
        target_book.file = None
        target_book.save()

        self.assertFalse(bool(target_book.file))

        # Re-run seeding: should heal the missing file stub
        call_command("seed_curriculum", stdout=StringIO())

        target_book.refresh_from_db()
        self.assertTrue(bool(target_book.file), "Book file was not healed by seed_curriculum")
        self.assertTrue(Path(target_book.file.path).exists())

    def test_seeding_resets_tampered_subject_data(self):
        """Stress: If subject fields are tampered with (Draft status, 0 price), re-seeding resets them."""
        call_command("seed_curriculum", stdout=StringIO())

        target_sub = Subject.objects.get(code="EASA-SMS-HF")
        target_sub.status = SubjectStatus.DRAFT
        target_sub.price = Decimal("0.00")
        target_sub.duration = "0 Hours"
        target_sub.save()

        # Re-run seeding
        call_command("seed_curriculum", stdout=StringIO())

        target_sub.refresh_from_db()
        self.assertEqual(target_sub.status, SubjectStatus.ACTIVE)
        self.assertEqual(target_sub.price, Decimal("349.00"))
        self.assertEqual(target_sub.duration, "28 Hours")

    def test_seeded_books_view_only_streaming_end_to_end(self):
        """Stress: All 25 seeded books must be streamable via view-only endpoint with valid PDF headers."""
        call_command("seed_curriculum", stdout=StringIO())
        self.client.force_authenticate(user=self.student_user)

        for book in Book.objects.all():
            view_url = f"/api/v1/curriculum/books/{book.id}/view/"
            response = self.client.get(view_url)

            self.assertEqual(response.status_code, 200, f"Streaming failed for book {book.title}: {response.status_code}")
            self.assertEqual(response.headers.get("Content-Type"), "application/pdf")

            content_disp = response.headers.get("Content-Disposition", "")
            self.assertTrue(content_disp.startswith("inline"), f"Content-Disposition not inline: {content_disp}")
            self.assertNotIn("attachment", content_disp.lower())

            # Read stream chunks
            streamed_content = b"".join(response.streaming_content)
            self.assertTrue(
                streamed_content.startswith(b"%PDF-1.4"),
                f"Streamed content for {book.title} does not start with PDF magic bytes",
            )

    def test_clear_flag_clean_reset_and_reseed(self):
        """Stress: Verify --clear resets dirty state and re-seeds clean canonical dataset."""
        call_command("seed_curriculum", stdout=StringIO())

        # Inject extra dummy records
        dummy_sub = Subject.objects.create(
            code="DUMMY-01",
            title="Spurious Subject",
            category=SubjectCategory.COURSE,
        )
        Book.objects.create(
            subject=dummy_sub,
            title="Spurious Book",
        )
        Note.objects.create(
            subject=dummy_sub,
            title="Spurious Note",
            content="Junk content",
        )

        self.assertEqual(Subject.objects.count(), 25)
        self.assertEqual(Book.objects.count(), 26)
        self.assertEqual(Note.objects.count(), 26)

        # Call seed_curriculum with --clear
        out = StringIO()
        call_command("seed_curriculum", clear=True, stdout=out)

        self.assertIn("Cleared existing curriculum records", out.getvalue())
        self.assertEqual(Subject.objects.count(), 24)
        self.assertEqual(Book.objects.count(), 25)
        self.assertEqual(Note.objects.count(), 25)
        self.assertFalse(Subject.objects.filter(code="DUMMY-01").exists())

    def test_exact_dataset_distribution_and_sms_hf_anomaly(self):
        """Stress: Verify distribution invariant: EASA-SMS-HF has 2 books & 2 notes; all others have 1 & 1."""
        call_command("seed_curriculum", stdout=StringIO())

        sms_hf = Subject.objects.get(code="EASA-SMS-HF")
        self.assertEqual(sms_hf.books.count(), 2)
        self.assertEqual(sms_hf.notes.count(), 2)

        other_subjects = Subject.objects.exclude(code="EASA-SMS-HF")
        self.assertEqual(other_subjects.count(), 23)

        for sub in other_subjects:
            self.assertEqual(
                sub.books.count(),
                1,
                f"Subject {sub.code} expected 1 book, got {sub.books.count()}",
            )
            self.assertEqual(
                sub.notes.count(),
                1,
                f"Subject {sub.code} expected 1 note, got {sub.notes.count()}",
            )

        # Verify subcategory distribution
        part145_count = Subject.objects.filter(subcategory="EASA PART-145 & PART-M").count()
        part66_count = Subject.objects.filter(subcategory="EASA PART 66 - MODULES").count()
        self.assertEqual(part145_count, 6)
        self.assertEqual(part66_count, 18)

    def test_seed_execution_performance_budget(self):
        """Stress: seed_curriculum execution must finish within standard 3-second budget."""
        import time

        start_time = time.perf_counter()
        call_command("seed_curriculum", stdout=StringIO())
        duration = time.perf_counter() - start_time

        self.assertLess(
            duration,
            3.0,
            f"seed_curriculum took {duration:.2f}s, exceeding 3.0s performance budget",
        )

