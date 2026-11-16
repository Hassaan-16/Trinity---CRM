"""
Automated Test Suite for Feature 1 / Requirement R5 (Production .gitignore).

Verifies that the repository root .gitignore exists and enforces strict production
cleanliness across 8 required categories (Bytecode, Virtual Environments, Local Databases,
Media Uploads, Static Builds, Frontend Builds & Dependencies, Environment & Secrets, and
Multi-Agent Orchestration Metadata).

Covers Tier 1 (Functional Coverage - 5 tests) and Tier 2 (Boundary & Corner Cases - 5 tests)
in accordance with TEST_INFRA.md and SCOPE.md.
"""

import fnmatch
from pathlib import Path
from django.conf import settings
from django.test import TestCase


class BaseGitignoreTestCase(TestCase):
    """Shared base providing parsed .gitignore rules and repository root path resolution."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Resolve repository root from settings.BASE_DIR (backend/)
        cls.root_dir = Path(settings.BASE_DIR).parent
        cls.gitignore_path = cls.root_dir / ".gitignore"

        # Fallback if invoked from a different working directory
        if not cls.gitignore_path.exists():
            cls.gitignore_path = Path(__file__).resolve().parents[4] / ".gitignore"
            cls.root_dir = cls.gitignore_path.parent

        if cls.gitignore_path.exists():
            cls.raw_content = cls.gitignore_path.read_text(encoding="utf-8")
            cls.active_rules = [
                line.strip()
                for line in cls.raw_content.splitlines()
                if line.strip() and not line.strip().startswith("#")
            ]
        else:
            cls.raw_content = ""
            cls.active_rules = []

    def simulate_ignore(self, path_str: str) -> bool:
        """
        Simulate Git ignore evaluation for a candidate file path.
        Returns True if the path matches any active ignore rule.
        """
        normalized_path = path_str.replace("\\", "/")
        parts = normalized_path.split("/")

        for rule in self.active_rules:
            # Skip negated patterns for standard positive matching
            if rule.startswith("!"):
                continue

            cleaned_rule = rule.rstrip("/")

            # Direct match or glob match against full path
            if fnmatch.fnmatch(normalized_path, rule) or fnmatch.fnmatch(normalized_path, cleaned_rule):
                return True

            # Match with wildcards
            if fnmatch.fnmatch(normalized_path, f"*{cleaned_rule}*"):
                return True

            # Match individual path components (e.g. __pycache__ or .venv in any folder)
            for part in parts:
                if fnmatch.fnmatch(part, cleaned_rule):
                    return True

        return False


class GitignoreTier1FunctionalTestCase(BaseGitignoreTestCase):
    """Tier 1: Core functional verification of .gitignore existence and required categories."""

    def test_01_gitignore_file_presence_and_accessibility(self):
        """TC-T1-GIT-01: .gitignore file exists at repository root, is readable UTF-8, and non-empty."""
        self.assertTrue(
            self.gitignore_path.exists(),
            f"Production .gitignore missing at expected path: {self.gitignore_path}",
        )
        self.assertTrue(self.gitignore_path.is_file(), ".gitignore must be a regular file.")
        self.assertGreater(
            len(self.raw_content),
            500,
            ".gitignore content is unexpectedly truncated or empty (<500 bytes).",
        )
        self.assertGreater(
            len(self.active_rules),
            50,
            ".gitignore should contain comprehensive production rules (>50 active rules).",
        )

    def test_02_bytecode_and_python_cache_rules(self):
        """TC-T1-GIT-02: Bytecode and compilation caches are strictly ignored."""
        required_patterns = [
            "__pycache__/",
            "*.py[cod]",
        ]
        for pattern in required_patterns:
            self.assertIn(
                pattern,
                self.active_rules,
                f"Required bytecode ignore pattern missing: {pattern}",
            )

        # Additional standard Python artifacts
        self.assertIn("*$py.class", self.active_rules)
        self.assertIn("*.so", self.active_rules)
        self.assertIn("*.pyd", self.active_rules)

    def test_03_virtual_environments_rules(self):
        """TC-T1-GIT-03: Python virtual environments (root and backend-scoped) are ignored."""
        required_venv_patterns = [
            ".venv/",
            "venv/",
            "backend/.venv/",
        ]
        for pattern in required_venv_patterns:
            self.assertIn(
                pattern,
                self.active_rules,
                f"Required virtual environment ignore pattern missing: {pattern}",
            )

        # Standard variants
        self.assertIn("env/", self.active_rules)

    def test_04_local_databases_media_and_static_rules(self):
        """TC-T1-GIT-04: Local SQLite databases, media uploads, and collected staticfiles are ignored."""
        # Local databases
        self.assertIn("*.sqlite3", self.active_rules)
        self.assertIn("db.sqlite3", self.active_rules)
        self.assertIn("backend/db.sqlite3", self.active_rules)

        # Media uploads (prevent leaking uploaded book PDFs or media)
        self.assertIn("media/", self.active_rules)
        self.assertIn("backend/media/", self.active_rules)

        # Static build outputs
        self.assertIn("staticfiles/", self.active_rules)
        self.assertIn("backend/staticfiles/", self.active_rules)

    def test_05_frontend_artifacts_and_secrets_rules(self):
        """TC-T1-GIT-05: Node modules, Vite builds, environment files, secrets, and .agents/ are ignored."""
        # Frontend builds & dependencies
        self.assertIn("node_modules/", self.active_rules)
        self.assertIn("dist/", self.active_rules)
        self.assertIn(".vite/", self.active_rules)

        # Environment & Secrets
        self.assertIn(".env", self.active_rules)
        self.assertIn("*.env", self.active_rules)
        self.assertIn("backend/.env", self.active_rules)

        # Agent coordination metadata
        self.assertIn(".agents/", self.active_rules)
        self.assertIn("**/.agents/", self.active_rules)


class GitignoreTier2BoundariesTestCase(BaseGitignoreTestCase):
    """Tier 2: Boundary conditions, whitelisting negations, simulator matching, and safety checks."""

    def test_06_whitelisted_templates_and_examples(self):
        """TC-T2-GIT-06: Explicit negation rules allow committed template files and examples."""
        # Whitelisted configuration templates must remain committable
        whitelisted_patterns = [
            "!.env.example",
            "!*.env.example",
            "!frontend/.env.example",
            "!.env.template",
            "!.vscode/extensions.json",
        ]
        for pattern in whitelisted_patterns:
            self.assertIn(
                pattern,
                self.active_rules,
                f"Expected whitelisted template pattern missing: {pattern}",
            )

    def test_07_sqlite_wal_and_journal_boundary_rules(self):
        """TC-T2-GIT-07: SQLite concurrent mode artifacts (-wal, -shm, -journal) are ignored."""
        sqlite_boundary_patterns = [
            "*.sqlite3-wal",
            "*.sqlite3-shm",
            "*.sqlite3-journal",
            "*.sqlite",
            "*.db",
        ]
        for pattern in sqlite_boundary_patterns:
            self.assertIn(
                pattern,
                self.active_rules,
                f"SQLite crash-recovery / journal pattern missing: {pattern}",
            )

    def test_08_os_ide_and_temporary_artifacts_rules(self):
        """TC-T2-GIT-08: Operating system files, IDE caches, and scratch files are ignored."""
        os_and_ide_patterns = [
            ".idea/",
            ".vscode/*",
            ".cursor/",
            "backend/.cursor/",
            ".DS_Store",
            "Thumbs.db",
            "~$*.docx",
            "*.tmp",
            "*.temp",
        ]
        for pattern in os_and_ide_patterns:
            self.assertIn(
                pattern,
                self.active_rules,
                f"OS / IDE boundary pattern missing: {pattern}",
            )

    def test_09_path_matching_simulation(self):
        """TC-T2-GIT-09: Path matching simulator confirms realistic candidate paths are ignored."""
        realistic_dirty_paths = [
            "backend/.venv/Scripts/python.exe",
            "backend/project/curriculum/__pycache__/models.cpython-314.pyc",
            "backend/db.sqlite3",
            "backend/media/books/sample_manual.pdf",
            "backend/staticfiles/admin/css/base.css",
            "frontend/node_modules/react/index.js",
            "frontend/dist/index.html",
            "frontend/.vite/deps_temp/package.json",
            ".env",
            "backend/.env",
            ".agents/teamwork/plan.md",
        ]
        for dirty_path in realistic_dirty_paths:
            self.assertTrue(
                self.simulate_ignore(dirty_path),
                f"Path matching simulator failed to match ignored path: {dirty_path}",
            )

    def test_10_no_blanket_wildcard_source_corruption(self):
        """TC-T2-GIT-10: Adversarial boundary check ensuring source files are not blanket-ignored."""
        # Ensure no accidental blanket wildcards that would hide code
        self.assertNotIn("*", self.active_rules, "Blanket '*' rule detected — will corrupt git tracking.")
        self.assertNotIn("**", self.active_rules, "Blanket '**' rule detected — will corrupt git tracking.")
        self.assertNotIn("*.py", self.active_rules, "Blanket '*.py' rule detected — will ignore all Python source.")
        self.assertNotIn("*.js", self.active_rules, "Blanket '*.js' rule detected — will ignore JavaScript source.")
        self.assertNotIn("*.jsx", self.active_rules, "Blanket '*.jsx' rule detected — will ignore React source.")
        self.assertNotIn("*.html", self.active_rules, "Blanket '*.html' rule detected — will ignore HTML templates.")
        self.assertNotIn("*.css", self.active_rules, "Blanket '*.css' rule detected — will ignore stylesheets.")
