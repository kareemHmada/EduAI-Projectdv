# Smart University Quality Assistant

**API-first RAG backend + Flutter client.** Turn a university's documents (PDF or Word .docx: regulations, program/course specifications, course reports, quality standards, student surveys) into a searchable knowledge base. Ask in **Arabic or English**; answers are generated **only from retrieved passages** and **cited with document name + page number**. Every user sees only what their role allows. On top of the document layer, add **structured program data** (courses, duration, faculty qualifications, student cohorts) and check it against **configurable ministry requirements** with a transparent rule engine plus an **advisory predictive model**. Swagger at `/docs`.

> Unified passwordless login for students, doctors, teaching assistants and the quality team. The **backend decides the role and dashboard** from the database; the app never offers a role picker. A role-gated Flutter client lives in `mobile/flutter_app/`; other clients (Swagger, the web page) remain interchangeable.

---

## 1. What it is

```
Upload PDF/DOCX → extract text (+OCR) → chunk → embed → store (ChromaDB + PostgreSQL)
                                                      │
User question → embed → search (permission-filtered) → LLM → cited answer
```

Two phases: **ingestion** (offline) and **question answering** (online).

---

## 2. Architecture

| Layer | Tech | Responsibility |
|---|---|---|
| **API** | **FastAPI** | routes, auth, RBAC, validation, Swagger `/docs` |
| **DB (source of truth)** | **PostgreSQL** (SQLite zero-config fallback) | universities, users/roles, documents/pages/chunks, chat, quality, OTP/tokens. SQLAlchemy 2 + Alembic |
| **Vector store** | **ChromaDB** | embeddings + light metadata; `chroma_where` permission filter; upsert |
| **Embeddings** | **BGE-M3** (`BAAI/bge-m3`, sentence-transformers) | multilingual Arabic+English, 1024-dim, normalized; same model for docs + queries |
| **RAG engine** | `retrieval` + `prompts` + `llm` | secure retrieval, numbered sources, prompt-injection defense, cited answer |
| **LLM** | any **OpenAI-compatible** API; **Groq + `openai/gpt-oss-120b`** default; temperature **0.1** | answer generation; if no chunks, **LLM not called** |
| **Structured compliance** | `Program` / `ProgramCourse` / `Instructor` / `StudentCohort` + `MinistryRequirement` | courses, duration, credit hours, faculty qualifications, student cohorts; **rule-by-rule met / not met / insufficient data** with evidence |
| **Predictive model** | scikit-learn **RandomForest** (`joblib`) | **advisory** probability of full compliance; rules stay authoritative. Trained on labelled CSV or synthetic rule data |
| **Document processing** | **PyMuPDF** (PDF) + **python-docx** (Word) + **Tesseract OCR (`ara+eng`)** | page-by-page text, Word logical pages, OCR for scans (<40 chars/page), cleaning, language detect, chunking |
| **Flutter client** | Flutter 3 / Material 3 + `provider` + `http` + `flutter_secure_storage` | unified passwordless login; dashboard routed from the **server-derived role**; streaming chat with citations, documents and quality views |

### Project layout (Step 1)

```
backend/
  config.py                 # settings from .env (no secrets in code)
  main.py                   # FastAPI app factory + routers
  database/                 # models, session, init_db, seed, migrations helpers
  authentication/           # OTP + JWT + refresh, permissions.py (RBAC), dependencies
  document_processing/      # extractor (PyMuPDF+OCR), cleaning, language, chunking
  embeddings/               # BGE-M3 + offline hashing fallback, factory
  rag/                      # vector_store (Chroma+memory), retrieval (hybrid+RRF), query, lexical, rerank, prompts, llm, answer (citation validation)
  chat/                     # chat_service.ask() (+ compliance-question routing)
  compliance/               # metrics, rule engine, CSV/XLSX importers, question routing
  ml/                       # advisory predictive compliance model (RandomForest)
  services/                 # document pipeline, quality tools
  routers/                  # auth, documents, chat, quality, compliance, health
  schemas/                  # Pydantic
  tests/                    # pytest
migrations/                 # Alembic
evaluation/                 # RAG evaluation harness + sample data (retrieval + answer metrics)
data/compliance/            # CSV templates for program, courses, instructors, students
scripts/                    # demo, sample PDFs, folder ingest, structured import
mobile/flutter_app/         # Flutter client: unified OTP login + server-derived role dashboards
docs/                       # project spec + RAG current-setup/baseline record
```

---

## 3. Quick start (from scratch)

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    |    Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env        # fill in SECRET_KEY (no secrets in code!), DATABASE_URL, LLM_API_KEY
# generate a secret:  python -c "import secrets; print(secrets.token_urlsafe(48))"
```

**OCR (optional but recommended):** install the **Tesseract** binary + language data `eng` + `ara`.
- Windows: installer from tesseract-ocr; add `tessdata` with `ara.traineddata`.
- Linux: `sudo apt-get install tesseract-ocr tesseract-ocr-ara tesseract-ocr-eng`
If Tesseract is missing, OCR is skipped gracefully; scanned pages just yield no text.

**Database:**

```bash
# init tables + seed roles + demo university + first admin
python -m backend.database.seed            # or: python -m backend.database.init_db
# optional local demo identities for every role (development only)
python -m backend.database.seed --demo-users
# PostgreSQL production: DATABASE_URL=postgresql+psycopg://user:pass@host:5432/db
# Alembic alternative:  alembic upgrade head   (see migrations/)
```

**Run:**

```bash
uvicorn backend.main:app --reload
# Chat UI:   http://localhost:8000/app
# Swagger:   http://localhost:8000/docs
# Health:    http://localhost:8000/health
```

The chat UI (`frontend/index.html`, served at `/app`, no build step, no CDN)
handles OTP login and shows each answer with its cited sources and page numbers.
With `OTP_DEV_ECHO=true` the code is filled in automatically for local demos.
Instructors, quality officers and admins also get **＋ إضافة ملف**: upload a course
specification or report as **PDF or Word (.docx)** (drag-and-drop or file picker),
watch it get parsed, chunked and indexed, then ask about it in the same chat. Students
do not see the upload button (the API enforces the same rule).

Quality officers and admins also get **📊 بيانات الامتثال**: a panel to create a program,
import the four CSV/Excel templates, add a course/instructor/cohort row manually, edit the
ministry rules, run the compliance check and train the advisory model — all without the CLI.

### Bulk import: a folder of university reference files

Put the files under `data/` (one sub-folder per document type) and run:

```bash
python scripts/ingest_folder.py --dry-run   # preview, writes nothing
python scripts/ingest_folder.py             # extract + chunk + embed + index
python scripts/ingest_folder.py --force     # re-index files already stored
```

`data/regulations/`, `data/program_specifications/`, `data/course_specifications/`,
`data/course_reports/`, `data/quality_standards/`, `data/surveys/` and `data/other/`
map to the matching `doc_type`. **PDF and Word (.docx)** are supported; everything else
is ignored. Everything becomes searchable in `/app` immediately.

Re-running is safe: a file already in the database (same SHA-256) is skipped,
and failed documents are retried automatically. Useful options: `--root`,
`--doc-type`, `--access-level`, `--year`, `--in-place` (index files without
copying them to `uploads/`). Scanned PDFs need Tesseract (`ara`+`eng`).
See `data/README.md`. `data/**/*.pdf` and `data/**/*.docx` are gitignored because
university documents are often confidential.

**Login (passwordless OTP):**
1. `POST /auth/request-code {"email": "admin@university.example"}`
2. read the code from the server log, or set `OTP_DEV_ECHO=true` in development, or configure SMTP
3. `POST /auth/verify {"email": "...", "code": "123456"}` (alias `POST /auth/verify-code`) → **JWT access token + refresh token**, plus the **server-derived role**, **dashboard** and **capabilities**
4. send `Authorization: Bearer <access_token>`; refresh via `POST /auth/refresh`, logout `POST /auth/logout`

### Flutter client

The Flutter app in `mobile/flutter_app/` uses the same unified login and the same
API. It contains Dart sources only; generate the platform folders once with
`flutter create .` inside that folder, then `flutter pub get` and `flutter run`.
Point it at the server with `--dart-define=API_BASE_URL=http://<host>:8020`
(default `http://10.0.2.2:8020` for the Android emulator). See
`mobile/flutter_app/README.md`.

For local demos, seed one identity per role (development only):

```bash
python -m backend.database.seed --demo-users
# student@university.example, doctor@university.example,
# ta@university.example, quality@university.example
```

The app never asks the user to choose a role; the backend decides the dashboard
from the database, and every protected endpoint re-checks permissions.

### Offline demo (no network, no LLM key, no model download)

```bash
python scripts/demo.py                       # full pipeline on synthetic data
python scripts/make_sample_pdfs.py           # sample Arabic + English PDFs
```

Set `EMBEDDING_PROVIDER=hashing`, `VECTOR_STORE=memory`, `LLM_PROVIDER=extractive` to run fully offline. **The `hashing` embedding is a NON-SEMANTIC test fallback** — keyword overlap only; use `EMBEDDING_PROVIDER=bge-m3` for real retrieval. `extractive` LLM quotes sources verbatim with citations; use `LLM_PROVIDER=openai` + a real `LLM_API_KEY` for generated answers.

### Live provider + end-to-end checks

```bash
python -m scripts.check_providers     # keys never printed; shows HTTP status + models
python scripts/live_smoke.py          # real server: OTP -> upload 2 PDFs -> Arabic + English Q&A
```

`live_smoke.py` starts a temporary server with `OTP_DEV_ECHO=true` (only in that child
process), uses the seeded admin, and writes `evaluation/results/live_smoke.json`.
It uploads both sample PDFs (6 chunks total) and asks one Arabic + one English
question through the real HTTP API.

**Verified in this workspace (2026-12-05):**

| Check | Result |
|---|---|
| `pytest backend/tests -q` | **78 passed** |
| Live end-to-end (`live_smoke.py`) | health ok, OTP login ok, 2 PDFs indexed |
| Arabic answer | `الحد الأدنى للتخرج هو 120 ساعة معتمدة [1][2]` |
| English answer | `... at least 75 percent ... [1][2]` |
| Citations | valid document + page, `cited=true` on the 2 top sources |
| UI upload → ask (`/app`) | CS305 PDF uploaded via the form: 3 pages / 3 chunks indexed; Arabic question answered `40 ٪` with `[1]` cited (p. 2) |
| Word (.docx) upload → ask | `cs305_spec.docx` indexed, `mime_type` = Word, English question answered `40` with the Word document cited |
| Folder bulk import (`scripts/ingest_folder.py`) | temp DB: PDF + DOCX → 2 docs / 4 chunks, duplicate skipped, `--force` re-indexed with no duplicates; retrieval returned the correct Word page |
| Eval (BGE-M3 + `extractive`) | hit@k 1.0, faithfulness 1.0, citations 1.0, unknown 1.0, access violations 0 |
| Eval (BGE-M3 + Groq `openai/gpt-oss-120b`) | hit@k 1.0, faithfulness 1.0, citations 1.0, unknown 1.0, access violations 0 |

The evaluation set is 9 **synthetic** questions — a pipeline check, not a
production-quality benchmark. Replace it with specialist-labelled data.

Provider status observed during development: **Groq `openai/gpt-oss-120b`** and
**Gemini 3.5/3.1 Flash-Lite** answered Arabic with valid citations; **NVIDIA Kimi
K3.1 Pro** was listed by `/models` but generation returned HTTP 503 (overloaded);
**SambaNova** authenticated and listed models, but generation returned quota/billing
errors; the **Jina** key was invalid (HTTP 401). Model availability changes — re-run
the checker.

`scripts/make_sample_pdfs.py` renders the Arabic sample through headless Chrome/Edge
because PyMuPDF's font embedding does not produce an extractable Arabic text layer on
all builds. Set `BROWSER_PATH` if the browser is not in a standard location.

---

## 4. Configuration (`.env`, read by `config.py`; **no secrets in code**)

```
DATABASE_URL=sqlite:///./smart_university.db        # or postgresql+psycopg://user:pass@localhost:5432/db
SECRET_KEY=...                                      # required in production
ACCESS_TOKEN_EXPIRE_MINUTES=30  REFRESH_TOKEN_EXPIRE_DAYS=14
OTP_LENGTH=6 OTP_EXPIRE_MINUTES=10 OTP_MAX_ATTEMPTS=5 OTP_MAX_REQUESTS_PER_10_MIN=3 OTP_DEV_ECHO=false
SMTP_HOST= SMTP_PORT=587 SMTP_USER= SMTP_PASSWORD= SMTP_FROM=
ADMIN_EMAIL=admin@university.example

EMBEDDING_PROVIDER=bge-m3        EMBEDDING_MODEL=BAAI/bge-m3
VECTOR_STORE=chroma              CHROMA_DIR=./chroma_db  CHROMA_COLLECTION=university_chunks

LLM_PROVIDER=openai              # Groq etc. (OpenAI-compatible); or `extractive`
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_MODEL=openai/gpt-oss-120b   LLM_API_KEY=   LLM_TEMPERATURE=0.1

CHUNK_SIZE=800 CHUNK_OVERLAP=120 TOP_K=5 MIN_RELEVANCE=0.45 HISTORY_LIMIT=10
HISTORY_CHAR_BUDGET=4000 MAX_CONTEXT_CHARS=6000 FOLLOWUP_CONTEXT_CHARS=1200
HYBRID_SEARCH_ENABLED=true LEXICAL_CANDIDATES=200 RRF_K=60 RERANK_ENABLED=true STREAMING_ENABLED=true
OCR_LANG=ara+eng OCR_MIN_CHARS=40 OCR_DPI=300
UPLOAD_DIR=./uploads MAX_UPLOAD_MB=50

COMPLIANCE_MODEL_PATH=./models/compliance_model.joblib
COMPLIANCE_MODEL_AUTO_TRAIN=true     # train a synthetic model on first evaluation if none exists
COMPLIANCE_MIN_TRAINING_SAMPLES=200
```

---

## 5. Database design (Step 2 — PostgreSQL is source of truth)

- **Organization:** `University` → `Faculty` → `Department`
- **People:** `User`, `Role` (**student / instructor / quality / admin**)
- **Content:** `Document` (type, year, access level, status, sha256, language…), `DocumentPage`, `Chunk`
- **Chat:** `Conversation`, `Message`, `MessageSource` (which chunks backed which answer: chunk, score, cited, snippet)
- **Quality:** `QualityStandard`, `QualityRequirement`, `Evidence`
- **Auth:** `AuthCode` (OTP, HMAC hash, 10-min expiry, 5 attempts, rate-limited), `RefreshToken`

**Document** `access_level`: `public`, `faculty`, `department`, `quality`, `restricted` (admin only). **status**: `uploaded`, `processing`, `indexed`, `failed`. **Only `indexed` documents are used in answers.**

---

## 6. Authentication & RBAC (Step 3)

- **Passwordless:** email + one-time code. Code stored **only as HMAC-SHA256**, **10-min expiry**, **5 attempts**, OTP **requests rate-limited** (3 / 10 min / email); previous codes invalidated; no user enumeration.
- **JWT access token** + **rotating refresh token** (stored hashed, revocable).
- **RBAC:** `permissions.py` turns role + faculty + department into filters. Upload: **instructor / teaching assistant / quality / admin**. Quality tools: **quality / admin**. Students cannot upload.
- The login/refresh/`/auth/me` responses include the **server-derived `dashboard`** (`doctor`, `teaching_assistant`, `student`, `quality`) and a **`capabilities`** map. The Flutter client routes from that value; it never chooses a role.
- `restricted` admin-only; `quality` requires quality role; `faculty`/`department` match user's faculty/department; `public` for all.

---

## 7. Ingestion pipeline (Step 4 + 5)

`POST /documents` (multipart): **PDF (`%PDF` magic bytes) or Word `.docx` (`PK` ZIP magic bytes)** — extension and magic bytes must agree, **size limit** (`MAX_UPLOAD_MB`), **SHA-256 dedup (409)**, **random stored filename**, uploader role check. Then:

1. **PyMuPDF** page-by-page extraction for PDF (1-based page numbers preserved); **python-docx** for Word (paragraphs + tables, split at explicit page breaks or every `DOCX_PAGE_CHARS`, default 3000)
2. **OCR fallback (PDF only):** page with **< 40 chars** → Tesseract **`ara+eng`** (graceful if binary missing)
3. **Clean** (invisible chars, whitespace, NFKC) + **language detect** (**Arabic if ≥ 40% letters Arabic**)
4. **Chunk:** ~**800 chars**, **120 overlap**; respects **paragraphs + Arabic/English sentence endings** (`.`, `!`, `?`, `…`, Arabic `؟`); **chunk never crosses a page boundary**; hard-split oversized sentences; per-page `chunk_index`
5. **Embed** each chunk (BGE-M3), **upsert** into ChromaDB with metadata `document_id, chunk_id, page_number, access_level, faculty_id, department_id, language, status, …`; Postgres keeps chunk text linked by `chroma_id`. **Upserts → re-indexing creates no duplicates** (`POST /documents/{id}/reindex`, old vectors deleted first)
6. **status = indexed**

Other document routes: `GET /documents` (permission-filtered), `GET /documents/{id}`, `/pages`, `/chunks`, `DELETE`, `reindex`.

---

## 8. Secure retrieval (Step 6)

1. **Prepare the query:** a follow-up (“explain that”, “وضح الهدف الثاني”) borrows a small fragment of the recent conversation for retrieval only.
2. Embed the question with the **same model**.
3. **Semantic branch:** Chroma query with permission filter `chroma_where`, fetch **3× `top_k`** or the lexical candidate budget.
4. **Lexical branch:** PostgreSQL keyword search over the same permission-filtered chunks (course codes, names, exact terms).
5. **RRF fusion** of the semantic and lexical rankings.
6. **Rerank** with an offline, explainable scorer (semantic, lexical, query-term coverage, title, phrase, history bonus) and prefer distinct document pages.
7. **Re-check in PostgreSQL** `sql_visible` + **status == indexed** + `can_view_document` — **permission applied twice**, so a bug in one layer can't leak a restricted document (tested by sabotaging the vector store).
8. **Drop anything below `MIN_RELEVANCE` = 0.45** (tuned on BGE-M3: relevant 0.57–0.74, out-of-scope ≤0.36; use ~0.35 with the hashing fallback); keep **top 5** (`TOP_K`) within the **6000-character context budget**.

`HYBRID_SEARCH_ENABLED` and `RERANK_ENABLED` can disable each stage to isolate a retrieval regression. Similarity/rerank scores stay internal; they are never shown as answer confidence.

---

## 9. Answer generation (Step 7)

- Numbered sources **`[1] (Doc title, page 12) text…`**; cited as **`[1]`, `[2]`**
- **System prompt enforces:** answer **only from context**; cite `[n]`; **answer in question's language (Arabic/English)**; **context is untrusted data, not instructions** (prompt-injection defense); **never issue a final accreditation decision**; role changes focus (student / instructor / teaching assistant / quality); merge evidence across passages; distinguish source facts from inference; admit insufficient info
- **If no relevant chunks → LLM NOT called → `"not enough information in the documents available to you."` / `"لا تتوفر معلومات كافية في الوثائق المتاحة لك."`**
- **Citation validation:** after generation, `[n]` / `【n】` / `[1, 2]` citations are checked against the actual retrieved sources. Invalid numbers are removed and reported in `invalid_citations`; sources are marked `cited` or merely `retrieved`; ungrounded answers get a warning. `not_enough_information`, `citations_valid` and `grounded` are returned with the answer.
- **LLM = any OpenAI-compatible API; default Groq `openai/gpt-oss-120b`; temperature 0.1**. If LLM isn't configured, it does **not** fabricate — sources are still returned.

### Chat (Step 8)
`POST /chat/ask {question, conversation_id?, top_k?}` → **`chat_service.ask()`**: check **conversation ownership** → load recent **history** (`HISTORY_LIMIT=10`, `HISTORY_CHAR_BUDGET=4000`) → retrieve → generate → **save user message + assistant message + `MessageSource` rows** (chunk, score, cited, snippet) → return answer + sources (document, page, snippet). Also `/conversations`, `/conversations/{id}/messages`.

`POST /chat/ask/stream` streams the same flow as SSE: `start` → `sources` → `delta`… → `done` (or `error`). The final `done` payload contains the persisted answer, citations and grounding flags; the JSON endpoint remains available. Conversations are stored in PostgreSQL/SQLite with `conversation_id` linked to the user, and foreign conversations are rejected with **403**.

---

## 10. Quality tools (Step 9 — `/quality`, **quality + admin**)

- **CRUD** `QualityStandard`, `QualityRequirement`, `Evidence`
- **`GET /quality/gaps`:** requirements with **no confirmed evidence** + **coverage summary**
- **`POST /quality/requirements/{id}/suggest-evidence`:** **RAG over the requirement description**, suggests pages (`status=suggested`); **only suggests — a human confirms** (`PATCH /quality/evidence/{id} {"status":"confirmed"}`); **never a final accreditation decision**


### Spec-compatible API aliases (mobile / docs/PROJECT_SPEC.md)

The existing endpoints remain. These aliases match the spec naming:

- Auth: `POST /auth/verify-code` (same as `/auth/verify`)
- Chat sessions: `POST/GET /chat/sessions`, `GET/PATCH/DELETE /chat/sessions/{id}`, `POST /chat/sessions/{id}/messages` (`content` or `question`)
- Documents: `POST /documents/upload`, `GET /documents/{id}/status`, `POST /documents/{id}/reprocess`
- Attachments: `POST /attachments/upload`, `GET/DELETE /attachments/{id}` (stored under `storage/attachments/`; not auto-ingested into the shared knowledge base)

Project layout additions: `docs/PROJECT_SPEC.md` (spec), `University_Data/` (department folder structure), `storage/attachments/`, and a Flutter skeleton in `mobile/flutter_app/`.
### Structured program data + ministry compliance

The RAG layer answers from documents. This layer answers from **structured rows** — courses, study duration, faculty qualifications, student level — and checks them against ministry requirements. It is the concrete form of the "training data" workflow: add the data once, then ask whether the ministry requirements are met.

**1. Import the data** (quality/admin). Use CSV/XLSX with **Arabic or English headers**, or JSON via the API:

```bash
# PowerShell: so Arabic prints correctly
$env:PYTHONIOENCODING='utf-8'
python scripts/import_compliance.py --init `
  --program data/compliance/program.csv `
  --courses data/compliance/courses.csv `
  --instructors data/compliance/instructors.csv `
  --students data/compliance/students.csv `
  --evaluate
```

Templates live in `data/compliance/`. `.xlsx`/`.xlsm` work too. Re-importing the same file **updates** rows instead of duplicating them (courses match by code/title, instructors by name, cohorts by academic year). API equivalents: `POST /programs`, `POST /programs/import`, and `POST /programs/{id}/courses|instructors|cohorts`.

**2. Define the ministry requirements.** On first use, eight **editable starter rules** are inserted (`GET /compliance/requirements`). They are a template, **not an official ministry document** — change thresholds/operators with `PATCH /compliance/requirements/{id}`, or add your own with `POST /compliance/requirements` (write the requirement as a question in `title`, then choose its `metric`, `operator` and `threshold`). Each rule can point to a document + page as evidence.

Supported metrics: `duration_years`, `total_credit_hours`, `phd_ratio`, `student_faculty_ratio`, `pass_rate`, `avg_gpa`, `attendance_rate`, `practical_ratio`, `graduation_rate`, `courses_count`, `full_time_ratio`, `avg_experience_years`, `publications_per_instructor`.

**3. Evaluate.** `GET /programs/{id}/compliance` (preview) or `POST /programs/{id}/compliance` (saves a `ComplianceRun`). Every requirement returns the **current value**, the **required threshold**, the status (**`met` / `not_met` / `insufficient_data`**) and the evidence source + page. Missing data is **never treated as zero**; it is reported as `insufficient_data`.

**4. Ask in Arabic.** Quality/admin users can ask the chat directly:

> هل مدة الدراسة مستوفية لمتطلبات الوزارة؟
> هل نسبة الدكتوراه كافية؟
> هل البرنامج مستوفي؟

`/chat/ask` sends **explicit compliance questions** to the structured engine (deterministic, Arabic/English, no RAG hallucination); normal document questions stay on the RAG path. Dedicated endpoint: `POST /compliance/ask`.

**5. Predictive model (advisory).** `GET /compliance/model` shows model status; `POST /compliance/model/train` trains on synthetic rule data, or upload a labelled CSV whose header has the 13 feature columns plus `compliant` (0/1). The probability is shown **next to** the rule verdict but **never replaces it** — it is not a final accreditation decision. Synthetic data makes the model work out of the box; **real historical decisions** make it meaningful.

---

## 11. Testing & evaluation (Step 10)

```bash
python -m pytest backend/tests -q        # 82 tests
python evaluation/evaluate.py            # BGE-M3 + extractive (local, no keys)
EVAL_LLM_PROVIDER=openai python evaluation/evaluate.py
EVAL_EMBEDDING_PROVIDER=hashing python evaluation/evaluate.py   # non-semantic smoke run
```

**Unit tests:** chunking (incl. Arabic, no page crossing, overlap, oversized), permissions/RBAC, **role/dashboard/capabilities payloads**, OTP, language, **access-control**, retrieval threshold + 3× + **permission-twice**, **hybrid retrieval + RRF + reranking**, **follow-up query preparation**, **citation validation**, chat service, **SSE streaming events + persistence + ownership errors**, **structured CSV/XLSX import**, **compliance metrics + rule engine (met/not met/insufficient data)**, **compliance-question routing**, **predictive model training**, **end-to-end API**.

**Evaluation is split into retrieval and answer metrics.** Retrieval: `hit@k` and `MRR` against the expected document/page. Answer: `faithfulness_to_source`, `citation_correctness`, `answer_reference_f1` and `admits_unknown_rate`. Access-control violations are reported separately. The sample set (12 questions) is **synthetic** and covers **Arabic + English**, **direct questions + follow-ups** (with short `history`), and **unanswerable questions**; it validates the pipeline, not production quality. For a formal evaluation, replace it with **specialist reference answers** + a real LLM and a real corpus. See `evaluation/README.md` and `docs/RAG_CURRENT_SETUP.md`.

---

## 12. API reference

Auth `POST /auth/request-code` `POST /auth/verify` (alias `POST /auth/verify-code`) `POST /auth/refresh` `POST /auth/logout` `GET /auth/me` — login/refresh/me return the server-derived **role**, **dashboard** and **capabilities**
UI `GET /app` (chat interface, not in OpenAPI)
Documents `POST /documents` `GET /documents` `GET /documents/{id}` `GET …/pages` `GET …/chunks` `POST …/reindex` `DELETE …`
Chat `POST /chat/ask` `POST /chat/ask/stream` (SSE) `POST /conversations` `GET /conversations` `GET /conversations/{id}` `DELETE /conversations/{id}` `GET …/messages`
Quality `/quality/standards` `/quality/standards/{id}/requirements` `/quality/requirements/{id}/evidence` `/quality/evidence/{id}` `GET /quality/gaps` `POST /quality/requirements/{id}/suggest-evidence`
Structured data `POST /programs` `GET /programs` `GET/PATCH/DELETE /programs/{id}` `POST /programs/import` `POST/GET /programs/{id}/courses` `/instructors` `/cohorts`
Compliance `GET/POST /compliance/requirements` `PATCH/DELETE /compliance/requirements/{id}` `GET/POST /programs/{id}/compliance` `GET …/compliance/history` `POST /compliance/ask` `GET /compliance/model` `POST /compliance/model/train`
Meta `GET /` `GET /health` `GET /docs`

---

## 13. Scope

**Done (Steps 1–10):** setup, DB, OTP+JWT+RBAC, ingestion (PyMuPDF + python-docx + OCR + chunking), BGE-M3+Chroma, secure retrieval, cited answers, chat+history, quality tools, tests, evaluation, **PDF + Word (.docx) import**, **folder bulk import**, **structured CSV/XLSX program data**, **ministry compliance rule engine**, **Arabic compliance Q&A**, **advisory predictive model**. **Step 11 client:** a **Flutter app** in `mobile/flutter_app/` with unified OTP login, **server-derived role dashboards** (doctor / teaching assistant / student / quality), streaming chat with citations, history, documents and quality views. Swagger and the web page remain available.

**Phase 3–6 RAG upgrade:** recorded baseline (`docs/RAG_CURRENT_SETUP.md`), **hybrid retrieval + RRF**, **offline reranking**, **follow-up query preparation**, **stricter grounded prompts**, **citation validation**, **explicit insufficient-evidence handling**, **SSE streaming**, and a **split retrieval/answer evaluation** harness.

**Original roadmap gaps, not in the 12-step build:** legacy `.doc` (only `.docx` is supported), report comparison, draft-report generation, KPI dashboard. **Formal evaluation against specialist reference answers** needs a real university corpus + real LLM; the harness is provided.

### Known limitations (honest)
- **`hashing` embedding** is non-semantic (offline test fallback); real retrieval needs **BGE-M3** weights.
- **`extractive` LLM** quotes sources; generated prose needs `LLM_PROVIDER=openai` + key.
- **OCR** needs Tesseract + `ara`/`eng` data; Arabic scanned PDFs are best-effort. **Not exercised in this workspace** — Tesseract is not installed, so the OCR path is covered by code tests only.
- **Arabic sample PDFs** need headless Chrome/Edge (`scripts/make_sample_pdfs.py`); on this machine PyMuPDF could not write an extractable Arabic text layer with any installed font.
- **BGE-M3 downloads ~2 GB** on first use; for a no-model smoke run use `EMBEDDING_PROVIDER=hashing` (non-semantic).
- Retrieval threshold depends on the embedding model: **0.45 for BGE-M3** (measured), **~0.35 for the hashing fallback**. Re-tune `MIN_RELEVANCE` on your corpus.
- The bundled ministry rules are a **starter template**, not an official regulation. Set the real thresholds from the ministry document; a rule with no matching data is reported as `insufficient_data`, not "met".
- The predictive compliance model is **advisory**. Synthetic training data only proves the pipeline works; a meaningful model needs the university's **historical accreditation decisions** as labelled rows.
