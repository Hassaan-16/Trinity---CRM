# Phase 2 Implementation & Achievements: Curriculum Domain & Repository Hardening

**Project:** Trinity Aviation Academy — Educational Platform & CRM  
**Phase:** Phase 2 — Curriculum & Content Models (`project.curriculum`)  
**Status:** Completed & Verified (`243 / 243` Automated Backend Tests Passing)  
**Currency Standard:** Euro (`EUR`, `€`)  

---

## 1. Executive Summary

Phase 2 transitions the `project.curriculum` domain from its Phase 1 scaffold into a complete, production-hardened EASA curriculum management service and establishes repository-wide production hygiene.

### Core Achievements
1. **Curriculum Relational Data Layer:** Implemented `Subject`, `Book`, and `Note` models inheriting UUID primary keys and audit timestamps from `BaseModel`, backed by initial migration `0001_initial.py`.
2. **Complete Exclusion of Recertification Logic:** Per product scope directives, all recertification fields (`last_certified`, `recertification_interval_months`), status enums, and expiration calculations were omitted from models, migrations, serializers, views, admin panels, and seed data (deferred to a dedicated future milestone).
3. **Strict View-Only Technical Books:** Implemented inline PDF streaming (`GET /api/v1/curriculum/books/{id}/view/`) using `FileResponse(..., as_attachment=False, content_type="application/pdf")`. All download endpoints, `download_url` fields, and `Content-Disposition: attachment` headers are strictly excluded.
4. **Dual-Role RBAC Enforcement:** Implemented `IsAdminOrAuthenticatedReadOnly` granting read-only catalog and study access to authenticated `STUDENT` users while restricting all write/mutating operations (`POST`, `PUT`, `PATCH`, `DELETE`) to `ADMIN` users (`UserRole.ADMIN`, `is_staff`, `is_superuser`).
5. **Django Admin Workspace:** Configured `SubjectAdmin` (with `BookInline` and `NoteInline`), `BookAdmin`, and `NoteAdmin` for registrar management.
6. **Idempotent EASA Syllabus Seeding (`seed_curriculum`):** Built an atomic, idempotent management command seeding all **24 official EASA subjects** (**6 Part-145 / Part-M courses** and **18 Part-66 basic modules**), **25 technical handbooks**, and **25 revision study notes** priced in EUR (`€`).
7. **Production `.gitignore` & Cross-Platform LF Normalization:** Overhauled the root `.gitignore` across 11 production categories, added root `.gitattributes` enforcing `* text=auto eol=lf`, and normalized 100% of tracked text files to Unix `LF` line endings.
8. **Multi-Tier Automated Test Suite:** Delivered **225 curriculum & repository tests** across 16 modular test files, bringing total backend verification to **243 passing tests** (100% green).

---

## 2. Domain Models & Database Schema

Implemented in `backend/project/curriculum/models.py` and persisted via `backend/project/curriculum/migrations/0001_initial.py`:

### 2.1 `Subject` Model
Represents both EASA Part-145 / Part-M specialized courses and EASA Part-66 basic licensing modules.
- **Inherited Fields (`BaseModel`):** `id` (`UUIDField`, PK), `created_at` (indexed `DateTimeField`), `updated_at` (`DateTimeField`).
- **`code`:** `CharField(max_length=50, unique=True, db_index=True)` — Unique syllabus identifier (e.g., `EASA-SMS-HF`, `PART66-M01`).
- **`title`:** `CharField(max_length=255)` — Official course or module title.
- **`category`:** `CharField(max_length=20, choices=SubjectCategory.choices, db_index=True)` — `course` (`EASA Part-145 / Part-M Course`) or `module` (`EASA Part-66 Basic Module`).
- **`subcategory`:** `CharField(max_length=100, blank=True, default="")`.
- **`description`:** `TextField(blank=True, default="")`.
- **`price`:** `DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))` — Denominated in EUR (`€`).
- **`duration`:** `CharField(max_length=50, blank=True, default="")` — Training hours (e.g., `28 Hours`, `45 Hours`).
- **`status`:** `CharField(max_length=20, choices=SubjectStatus.choices, default="Active")` — `Active`, `Draft`, or `Archived`.
- **`icon`:** `CharField(max_length=50, blank=True, default="BookOpen")` — Frontend icon mapping identifier.
- **Default Ordering:** `["category", "code"]`.

### 2.2 `Book` Model
Represents view-only technical aviation handbooks attached to a `Subject`.
- **`subject`:** `ForeignKey(Subject, on_delete=CASCADE, related_name="books")`.
- **`title`:** `CharField(max_length=255)`.
- **`format`:** `CharField(max_length=50, default="PDF (upload)")`.
- **`file`:** `FileField(upload_to="books/%Y/%m/", null=True, blank=True)`.
- **`file_name`:** `CharField(max_length=255, blank=True, default="")`.
- **`file_size`:** `CharField(max_length=50, blank=True, default="")`.
- **`pages`:** `PositiveIntegerField(default=0)`.
- **Default Ordering:** `["created_at"]`.

### 2.3 `Note` Model
Represents high-yield revision summaries and chapter study cards attached to a `Subject`.
- **`subject`:** `ForeignKey(Subject, on_delete=CASCADE, related_name="notes")`.
- **`title`:** `CharField(max_length=255)`.
- **`read_time`:** `CharField(max_length=50, default="15 min")`.
- **`content`:** `TextField()`.
- **`order`:** `PositiveIntegerField(default=0)`.
- **Default Ordering:** `["order", "created_at"]`.

---

## 3. Security & Dual-Role RBAC

Implemented `IsAdminOrAuthenticatedReadOnly` in `backend/project/curriculum/api/v1/permissions.py`:

| Actor / Session State | Safe Methods (`GET`, `HEAD`, `OPTIONS`) | Mutating Methods (`POST`, `PUT`, `PATCH`, `DELETE`) |
| :--- | :--- | :--- |
| **Unauthenticated (Anonymous)** | `401 Unauthorized` (except public `/api/v1/curriculum/` health root) | `401 Unauthorized` |
| **Authenticated Inactive User (`is_active=False`)** | `403 Forbidden` | `403 Forbidden` |
| **Authenticated `STUDENT`** | `200 OK` (Catalog, Details, Notes, Inline Book View) | `403 Forbidden` |
| **Authenticated `ADMIN` / `is_staff` / `is_superuser`** | `200 OK` | `200 OK` / `201 Created` / `204 No Content` |

---

## 4. REST API v1 Endpoints, Serializers & View-Only Streaming

Configured across `serializers.py`, `views.py`, and `urls.py` under `/api/v1/curriculum/`:

### 4.1 API Endpoint Inventory

| Method | Endpoint | Purpose | Access |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/curriculum/` | Domain health & Phase 1 scaffold compatibility root | Public (`AllowAny`) |
| `GET` | `/api/v1/curriculum/subjects/` | Paginated catalog list (`?category=`, `?status=`, `?search=`, `?ordering=`) | Authenticated (`STUDENT` / `ADMIN`) |
| `POST` | `/api/v1/curriculum/subjects/` | Create a new course or module | `ADMIN` only |
| `GET` | `/api/v1/curriculum/subjects/{id}/` | Retrieve subject detail with nested `books` and `notes` arrays | Authenticated (`STUDENT` / `ADMIN`) |
| `PUT` / `PATCH` | `/api/v1/curriculum/subjects/{id}/` | Update subject metadata or EUR price | `ADMIN` only |
| `DELETE` | `/api/v1/curriculum/subjects/{id}/` | Delete subject and cascade-remove associated assets | `ADMIN` only |
| `GET` / `POST` | `/api/v1/curriculum/subjects/{id}/books/` | List or attach books scoped to a specific subject | `GET`: Auth / `POST`: `ADMIN` |
| `GET` / `POST` | `/api/v1/curriculum/subjects/{id}/notes/` | List or attach revision notes scoped to a specific subject | `GET`: Auth / `POST`: `ADMIN` |
| `GET` / `POST` | `/api/v1/curriculum/books/` | Global book listing (`?subject=`, `?format=`, `?search=`) & creation | `GET`: Auth / `POST`: `ADMIN` |
| `GET` / `PUT` / `PATCH` / `DELETE` | `/api/v1/curriculum/books/{id}/` | Retrieve, update, or delete individual book record | `GET`: Auth / Write: `ADMIN` |
| `GET` / `HEAD` | `/api/v1/curriculum/books/{id}/view/` | **View-only inline PDF stream** (`Content-Disposition: inline`) | Authenticated (`STUDENT` / `ADMIN`) |
| `GET` / `POST` | `/api/v1/curriculum/notes/` | Global note listing (`?subject=`, `?search=`, `?ordering=`) & creation | `GET`: Auth / `POST`: `ADMIN` |
| `GET` / `PUT` / `PATCH` / `DELETE` | `/api/v1/curriculum/notes/{id}/` | Retrieve, update, or delete individual study note | `GET`: Auth / Write: `ADMIN` |

### 4.2 Serializer & Defensive Engineering Highlights
- **View-Only Book Contract (`BookSerializer` & `BookViewSet.view`):**
  - Exposes computed read-only `view_url` (`/api/v1/curriculum/books/{id}/view/`).
  - Never exposes a `download_url` or `/download/` action.
  - Streams binary content with `as_attachment=False` and `content_type="application/pdf"`, gracefully returning `404 Not Found` if no file is attached or if the underlying file is missing from storage.
- **Query Optimization (`SubjectViewSet`):**
  - Uses `Count("books", distinct=True)` and `Count("notes", distinct=True)` annotations along with `prefetch_related("books", "notes")` to prevent N+1 queries on catalog and detail views.
- **Case-Insensitive Code & Price Validation (`SubjectCreateUpdateSerializer`):**
  - Trims whitespace on `code`, enforces case-insensitive uniqueness (`code__iexact`), rejects negative EUR prices (`< 0.00`), and validates `category` and `status` choices explicitly.
- **Defensive Filtering & Content Negotiation:**
  - `BookContentNegotiation` sets `URL_FORMAT_OVERRIDE = None` so `?format=PDF` filters books by format instead of being intercepted by DRF's renderer suffix negotiation.
  - `SubjectFilter`, `BookFilter`, and `NoteFilter` validate UUID query parameters safely so malformed UUIDs or injection payloads return an empty `200 OK` result set (`count: 0`) rather than unhandled `500` exceptions.
  - Invalid UUID path parameters in `get_object()` cleanly raise `Http404`.
  - `CurriculumPagination` defaults to `page_size = 50` (`max_page_size = 100`) so complete module/course catalogs load in a single request while enforcing standard pagination boundaries.

---

## 5. Django Admin Interface

Configured in `backend/project/curriculum/admin.py`:
- **`SubjectAdmin`:** Displays `code`, `title`, `category`, `subcategory`, `price`, `duration`, and `status`; supports filtering by `category`, `status`, and `created_at`; searches across `code`, `title`, and `description`; embeds `BookInline` and `NoteInline` (`TabularInline`, `extra = 0`).
- **`BookAdmin`:** Displays `title`, `subject`, `format`, `file_name`, `file_size`, `pages`, and `created_at` with format/category filtering and subject search.
- **`NoteAdmin`:** Displays `order`, `title`, `subject`, `read_time`, and `created_at` ordered by `["order", "created_at"]`.

---

## 6. Idempotent Curriculum Seeding Engine

Implemented `python manage.py seed_curriculum` (with optional `--clear` flag) in `backend/project/curriculum/management/commands/seed_curriculum.py`:
- Executes inside `transaction.atomic()` using `update_or_create()` keyed by `Subject.code`, `(subject, Book.title)`, and `(subject, Note.title)` so repeated executions never duplicate records or overwrite existing uploaded PDF files unnecessarily.
- Seeds **24 Subjects**, **25 Books** (with simulated `%PDF-1.4` binary streams), and **25 Study Notes**:

### 6.1 Seeded EASA Part-145 & Part-M Courses (6 Courses)
1. `EASA-SMS-HF` — Safety Management System + Human Factor (SMS + HF) Initial Course (`€349.00`, 28 Hours, 2 Books, 2 Notes)
2. `EASA-FTS-PH2` — Fuel Tank Safety (FTS) Initial Course (`€249.00`, 12 Hours, 1 Book, 1 Note)
3. `EASA-EWIS-TG` — Electrical Wiring Interconnect System Initial Course (`€249.00`, 14 Hours, 1 Book, 1 Note)
4. `CFM-56-FAM` — CFM 56-5B Engine Technical Familiarisation (`€320.00`, 24 Hours, 1 Book, 1 Note)
5. `AIR-HD-OPS` — Aircraft Handling Course (`€180.00`, 10 Hours, 1 Book, 1 Note)
6. `EASA-TTT-147` — Train the Trainer (`€380.00`, 32 Hours, 1 Book, 1 Note)

### 6.2 Seeded EASA Part-66 Basic Modules (18 Modules)
1. `PART66-M01` — Module 1: Mathematics (`€199.00`, 35 Hours)
2. `PART66-M02` — Module 2: Physics (`€199.00`, 40 Hours)
3. `PART66-M03` — Module 3: Electrical Fundamentals (`€219.00`, 45 Hours)
4. `PART66-M04` — Module 4: Electronic Fundamentals (`€199.00`, 35 Hours)
5. `PART66-M05` — Module 5: Digital Techniques / Electronic Instrument Systems (`€229.00`, 45 Hours)
6. `PART66-M06` — Module 6: Materials & Hardware (`€219.00`, 45 Hours)
7. `PART66-M07` — Module 7: Maintenance Practices (`€239.00`, 50 Hours)
8. `PART66-M08` — Module 8: Basic Aerodynamics (`€199.00`, 35 Hours)
9. `PART66-M09` — Module 9: Human Factors (`€199.00`, 35 Hours)
10. `PART66-M10` — Module 10: Aviation Legislation (`€249.00`, 45 Hours)
11. `PART66-M11` — Module 11: Aeroplane Aerodynamics, Structures and Systems (`€269.00`, 60 Hours)
12. `PART66-M12` — Module 12: Helicopter Aerodynamics, Structures and Systems (`€259.00`, 55 Hours)
13. `PART66-M13` — Module 13: Aircraft Aerodynamics, Structures and Systems (Avionic) (`€279.00`, 60 Hours)
14. `PART66-M14` — Module 14: Propulsion (`€249.00`, 45 Hours)
15. `PART66-M15` — Module 15: Gas Turbines (`€259.00`, 55 Hours)
16. `PART66-M16` — Module 16: Piston Engines (`€229.00`, 45 Hours)
17. `PART66-M17` — Module 17: Propellers (`€229.00`, 40 Hours)
18. `PART66-M18` — Module 18: Electric Powerplant (`€259.00`, 45 Hours)

---

## 7. Production Repository Hardening & Line-Ending Normalization

### 7.1 Unified Production `.gitignore`
Updated root `.gitignore` across 11 structured sections:
1. **Environment Variables, Secrets & Credentials** (`.env*`, keys, certs, JSON credentials, while explicitly whitelisting `!.env.example`, `!.env.template`, `!frontend/.env.example`, and `!backend/config/env/infisical.example`).
2. **Databases & Local Volumes** (`*.sqlite3`, WAL/SHM/journal files, `*.db`, Redis `*.rdb`, `postgres_data/`, `*.sql`).
3. **Logs, Diagnostics & Celery Locks** (`*.log*`, `debug.log*`, `celerybeat*`, `*.pid`).
4. **Python Bytecode, Caches & Packaging** (`__pycache__/`, `*.py[cod]`, `build/`, `dist/`, `*.egg-info/`).
5. **Virtual Environments** (`.venv/`, `backend/.venv/`, `venv/`, `env/`).
6. **Testing, Quality & Coverage** (`.coverage*`, `htmlcov/`, `.pytest_cache/`, `.ruff_cache/`, `.mypy_cache/`).
7. **Django Static & Media Uploads** (`media/`, `backend/media/`, `staticfiles/`, `backend/staticfiles/` — preventing uploaded PDF handbooks from leaking into Git).
8. **Frontend Dependencies & Builds** (`node_modules/`, `frontend/node_modules/`, `frontend/dist/`, `.vite/`).
9. **Reference Assets & Examples** (`examples/`, `example/`).
10. **IDE, Editor & OS Artifacts** (`.idea/`, `.vscode/*` with `!.vscode/extensions.json`, `.cursor/`, `.DS_Store`, `Thumbs.db`, `~$*.docx`, `*.tmp`).
11. **Multi-Agent Orchestration Metadata** (`.agents/`, `**/.agents/`).

### 7.2 Cross-Platform `LF` Enforcement (`.gitattributes`)
- Created root `.gitattributes` enforcing `* text=auto eol=lf` across Python, JS/JSX/TS/TSX, JSON, HTML, CSS, Markdown, YAML, TOML, SQL, and shell scripts (`*.sh`, `Makefile`) for seamless Windows + Linux Docker + Vercel interoperability, while explicitly marking binary assets (`*.pdf`, `*.docx`, `*.woff`, `*.woff2`, `*.sqlite3`, images) as `binary`.
- Configured repository Git settings (`core.autocrlf=false`, `core.eol=lf`), converted all remaining `CRLF` text files to pure `LF`, and renormalized the Git index (`git add --renormalize .`) with zero line-ending warnings.

---

## 8. Automated Verification & Test Suite Breakdown

Phase 2 introduced a modular test package under `backend/project/curriculum/tests/` containing **225 tests** across 16 test modules. Combined with Phase 1 tests, the full backend suite passes **243 / 243 tests** (`0` failures, `0` errors).

| Test Module | Test Count | Verification Scope |
| :--- | :---: | :--- |
| `test_scaffold.py` | 1 | Phase 1 `/api/v1/curriculum/` root health endpoint compatibility |
| `test_tier1_models.py` | 20 | `Subject`, `Book`, `Note` schema, UUIDs, cascading deletes, absence of recertification attributes |
| `test_tier1_rbac_permissions.py` | 7 | Dual-role RBAC (`ADMIN` vs `STUDENT` vs inactive vs anonymous) across endpoints |
| `test_tier1_catalog_and_view.py` | 11 | Catalog listing, category filtering, nested detail serialization, inline PDF `view` streaming |
| `test_tier2_boundaries.py` | 31 | Validation limits, duplicate codes, negative prices, missing files, invalid UUIDs, pagination bounds |
| `test_tier3_cross_feature.py` | 7 | End-to-end subject + nested book/note lifecycle, search/filter/order combinations |
| `test_tier4_workload_scenarios.py` | 5 | Realistic multi-subject registrar authoring and student reading workflows, query count efficiency |
| `test_admin_and_seed.py` | 14 | Django Admin views/inlines and `seed_curriculum` idempotency, `--clear` reset, exact 6+18 counts |
| `test_gitignore.py` | 10 | `.gitignore` rule verification, path matching simulation, negation whitelists, anti-wildcard checks |
| `test_tier5_adversarial_challenge.py` | 14 | Adversarial probes against download leakage, RBAC escalation, and payload injection |
| `test_tier5_adversarial_challenger_1.py` | 15 | Deep security & boundary probes on serializers, content negotiation, and HTTP verbs |
| `test_tier5_adversarial_challenger_2.py` | 29 | Exhaustive header inspection (`Content-Disposition`), malformed filter resilience, recertification absence |
| `test_challenger_m2_empirical_probes.py` | 12 | Empirical probes on `?format=` negotiation, nested route validation, and file streaming edge cases |
| `test_challenger_m2_it2_probes.py` | 11 | Iteration 2 regression probes on UUID filters, partial updates, and inactive user lockout |
| `test_challenger_m3_empirical_probes.py` | 25 | Empirical probes on admin permissions, seed data integrity, and EUR decimal precision |
| `test_challenger_m3_seed_stress.py` | 13 | Stress testing repeated `seed_curriculum` runs, partial record recovery, and file preservation |
| **Curriculum Suite Total** | **225** | **100% Passing** |
| **Full Backend Total (Phase 1 + Phase 2)** | **243** | **100% Passing (`python manage.py test`)** |

---

## 9. File Inventory Delivered in Phase 2

- `.gitignore` (Modified — unified production ignore rules)
- `.gitattributes` (Added — cross-platform LF enforcement)
- `backend/project/curriculum/models.py` (Modified — `Subject`, `Book`, `Note` models)
- `backend/project/curriculum/migrations/0001_initial.py` (Added — initial curriculum schema migration)
- `backend/project/curriculum/admin.py` (Modified — `SubjectAdmin`, `BookAdmin`, `NoteAdmin`, inlines)
- `backend/project/curriculum/api/v1/permissions.py` (Added — `IsAdminOrAuthenticatedReadOnly`)
- `backend/project/curriculum/api/v1/serializers.py` (Modified — Subject, Book, and Note serializers)
- `backend/project/curriculum/api/v1/views.py` (Modified — ViewSets, filters, inline PDF view action, pagination, content negotiation)
- `backend/project/curriculum/api/v1/urls.py` (Modified — DRF router registration)
- `backend/project/curriculum/management/commands/seed_curriculum.py` (Added — idempotent EASA catalog seeder)
- `backend/project/curriculum/tests/` (Added — modular 16-file, 225-test verification suite replacing single-file `tests.py`)
