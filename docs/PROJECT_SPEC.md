# Smart University Quality Assistant

## AI-Powered Academic Assistant & University Quality Management System

**Project type:** API-first RAG backend with Flutter mobile application\
**Primary languages:** Arabic and English\
**Target users:** Students, instructors, teaching assistants, quality
teams, and administrators

------------------------------------------------------------------------

## 1. Project Overview

Smart University Quality Assistant is a university platform that
combines an academic AI assistant with a university quality-evaluation
system.

The platform organizes academic documents by department and course.
Students and instructors can ask questions about lectures, tutorials,
sections, assignments, exams, and university regulations. The system
retrieves relevant passages from stored documents and generates answers
with source-file names and page numbers.

A separate quality-evaluation workflow compares academic evidence---such
as lectures, assignments, and exams---with official course and program
specifications and quality requirements. It reports matches, gaps, and
supporting evidence for human review.

The system uses **Retrieval-Augmented Generation (RAG)**. University
documents are processed and indexed in advance. At question time, the
system embeds the user's question, searches the existing vector index,
and sends only the most relevant retrieved passages to the language
model.

> Important distinction: the documents are not used to retrain the LLM
> automatically. They are indexed in a persistent knowledge base that
> the LLM can consult through RAG.

## 2. Main Goals

-   Create a separate logical knowledge space for each university
    department.
-   Organize documents by course, academic year, semester, type, and
    language.
-   Ingest many PDF files in bulk during initial setup.
-   Avoid re-embedding unchanged documents for every question.
-   Add or update documents incrementally without rebuilding the entire
    index.
-   Answer questions using retrieved university sources.
-   Return citations including document title, page number, and section
    when available.
-   Enforce user, role, and department permissions.
-   Compare academic content with official quality requirements.
-   Provide a Flutter mobile app with login, chat, chat history, and
    file/image attachments.
-   Support Arabic and English documents and questions.

## 3. Users and Roles

Suggested roles:

  -----------------------------------------------------------------------
  Role                                Main permissions
  ----------------------------------- -----------------------------------
  Student                             Ask questions and access documents
                                      permitted for their
                                      department/courses

  Instructor / Teaching Assistant     Access permitted course resources
                                      and use academic assistance

  Quality Team                        Access quality documents and run
                                      quality-evaluation workflows

  Department Admin                    Manage department documents and
                                      users within the permitted scope

  System Admin                        Manage university structure, roles,
                                      global settings, and system
                                      operations
  -----------------------------------------------------------------------

Permissions must be checked by the backend on every relevant request.
Hiding a screen in Flutter is not sufficient security.

## 4. Department and Document Organization

The platform supports departments such as:

-   IT Department
-   Railway Department
-   Textile Department
-   Food Industries Department

Each department has its own academic documents. Quality documents may be
shared across departments when the university's access rules allow it.

### Suggested folder structure

``` text
University_Data/
├── IT_Department/
│   ├── Machine_Learning/
│   │   ├── Lectures/
│   │   ├── Tutorials/
│   │   ├── Sections/
│   │   ├── Assignments/
│   │   └── Exams/
│   └── Database/
│       ├── Lectures/
│       └── Tutorials/
├── Railway_Department/
│   ├── Lectures/
│   ├── Tutorials/
│   └── Assignments/
├── Textile_Department/
│   ├── Lectures/
│   └── Tutorials/
├── Food_Industries/
│   ├── Lectures/
│   └── Tutorials/
└── Quality_Documents/
    ├── Regulations/
    ├── Course_Specifications/
    ├── Program_Specifications/
    └── Quality_Reports/
```

The folder structure is useful for initial discovery, but the database
metadata is the authoritative source after ingestion. Do not rely only
on folder names to enforce access permissions.

### Suggested document metadata

Each document should have metadata such as:

-   `document_id`
-   `title`
-   `department_id`
-   `course_id` (nullable for shared or university-level documents)
-   `document_type`
-   `academic_year`
-   `semester`
-   `language`
-   `version`
-   `access_level`
-   `uploaded_by`
-   `file_path` or secure object-storage key
-   `file_hash`
-   `processing_status`
-   `created_at`
-   `updated_at`

Each indexed chunk should retain:

-   `document_id`
-   `chunk_id`
-   `chunk_text`
-   `page_number`
-   `section_title` (when available)
-   `chunk_index`
-   relevant department/course/type metadata

## 5. Technology Stack

### Backend and AI

  -----------------------------------------------------------------------
  Component               Suggested technology    Responsibility
  ----------------------- ----------------------- -----------------------
  API backend             FastAPI                 REST APIs and
                                                  application logic

  Language                Python                  RAG and
                                                  document-processing
                                                  workflows

  PDF extraction          PyMuPDF                 Extract text and page
                                                  information

  OCR                     Tesseract or another    Extract text from
                          suitable OCR engine     scanned pages

  Chunking                Custom Python pipeline  Split text while
                          or LangChain utilities  preserving source
                                                  metadata

  Embeddings              BGE-M3                  Convert document chunks
                                                  and questions into
                                                  vectors

  Vector database         ChromaDB                Persistent semantic
                                                  search

  Relational database     PostgreSQL              Users, roles,
                                                  departments, courses,
                                                  documents, chats, and
                                                  metadata

  LLM                     Gemini API or another   Generate answers and
                          supported LLM           assist with quality
                                                  analysis

  Mobile app              Flutter and Dart        Android/iOS user
                                                  interface
  -----------------------------------------------------------------------

### Important deployment note

BGE-M3 can be hosted locally on the backend server, so document and
query embeddings do not have to be sent to Gemini. The server still
needs sufficient memory and compute resources to run the embedding
model.

The mobile app should call FastAPI. It should not connect directly to
ChromaDB, PostgreSQL, or a privileged LLM API key.

## 6. System Architecture

``` text
                 Flutter Mobile Application
                            |
                         HTTPS
                            |
                       FastAPI
                            |
              Authentication & Authorization
                            |
             +--------------+---------------+
             |                              |
       Chat / RAG API                Document API
             |                              |
      Query Embedding                Ingestion Engine
             |                              |
      ChromaDB Search             PDF Extraction / OCR
             |                              |
      Retrieved Chunks                  Chunking
             |                              |
       Gemini / LLM                  BGE-M3 Embeddings
             |                              |
       Answer + Sources              ChromaDB + PostgreSQL
             |
       Chat History in PostgreSQL

       Quality Evaluation Engine
             |
   Retrieve quality criteria and academic evidence
             |
   Compare / classify / cite / report for human review
```

## 7. RAG and Document Ingestion

The system has two independent workflows:

1.  **Ingestion Engine:** prepares documents and maintains the
    persistent knowledge base.
2.  **Question Answering Engine:** answers user questions using the
    already-indexed knowledge.

They share the databases but do not repeat each other's work.

### 7.1 Initial Bulk Ingestion

During initial setup, the ingestion process scans all configured
department and quality-document folders.

Recommended steps:

1.  Scan folders recursively and discover supported files.
2.  Validate file type and file size.
3.  Calculate a file hash to identify duplicates and unchanged files.
4.  Extract text page by page using PyMuPDF.
5.  Detect pages with insufficient extractable text and run OCR when
    appropriate.
6.  Clean extraction artifacts while preserving meaningful structure.
7.  Split text into chunks.
8.  Attach page number, section, document, course, and department
    metadata to each chunk.
9.  Generate embeddings using BGE-M3 in batches.
10. Store vectors and metadata in persistent ChromaDB collections.
11. Store document records and processing status in PostgreSQL.
12. Record errors and produce an ingestion summary.

The process should be resumable. If it stops halfway, it should continue
from unprocessed documents rather than duplicate all previous work.

### 7.2 Chunking

Chunking should preserve meaning and traceability.

Recommended initial settings to evaluate:

-   Chunk size: approximately 500--800 tokens.
-   Overlap: approximately 50--100 tokens.
-   Split on headings, paragraphs, and sentence boundaries when
    possible.
-   Keep page references for every chunk.
-   Avoid combining unrelated pages or sections unnecessarily.

These are starting values, not universal rules. Test them on real Arabic
and English university documents.

### 7.3 Incremental Ingestion

When an authorized user adds a new PDF:

1.  Validate and store the file securely.
2.  Calculate its hash.
3.  Check whether the same content is already indexed.
4.  Extract text and perform OCR if needed.
5.  Create chunks with metadata.
6.  Generate embeddings only for the new or changed chunks.
7.  Upsert the new vectors into ChromaDB.
8.  Update PostgreSQL processing records.
9.  Mark the document as ready only after successful indexing.

If a document changes, use its version and hash to decide which old
chunks must be replaced. Do not blindly append duplicate chunks.

### 7.4 Question Answering Workflow

For each new question:

1.  Authenticate the user.
2.  Determine the user's department, role, and allowed document scope.
3.  Generate an embedding for the question using the same embedding
    model/version used for the indexed documents.
4.  Search the existing ChromaDB index with metadata filters.
5.  Retrieve the most relevant chunks.
6.  Optionally rerank retrieved chunks for better relevance.
7.  Build a context containing the retrieved text and source metadata.
8.  Send the question and limited context to the LLM.
9.  Instruct the LLM to answer from the supplied evidence and say when
    evidence is insufficient.
10. Return the answer and source references.
11. Save the conversation and message metadata in PostgreSQL.

**The document embeddings are not regenerated when a user asks a
question.** Only the question is embedded, and a search is performed
against the existing index.

A vector search is not the same as reprocessing all PDFs. It is a query
against the persisted index.

### 7.5 Token and Cost Management

-   Run BGE-M3 locally when server resources permit.
-   Do not send all university PDFs to the LLM for every question.
-   Retrieve only a small, relevant set of chunks.
-   Limit context size and configure response length.
-   Cache suitable repeated queries where safe and where permissions are
    identical.
-   Track LLM token usage and API costs.
-   Use batch processing for initial ingestion.
-   Keep embedding-model versions consistent between indexing and
    querying.

The LLM still consumes input and output tokens when generating an
answer. RAG reduces the amount of context sent; it does not make LLM
generation token-free.

## 8. Databases

### 8.1 PostgreSQL

PostgreSQL stores structured and transactional data.

Suggested entities:

-   `universities`
-   `faculties`
-   `departments`
-   `roles`
-   `users`
-   `courses`
-   `academic_years`
-   `documents`
-   `document_versions`
-   `document_pages` (optional, depending on extraction design)
-   `ingestion_jobs`
-   `chat_sessions`
-   `chat_messages`
-   `attachments`
-   `quality_evaluations`
-   `quality_criteria`
-   `quality_evidence`

Use SQLAlchemy for ORM models and Alembic for database migrations if
following the existing backend plan.

### 8.2 ChromaDB

ChromaDB stores vector-indexed chunks and their searchable metadata.

Suggested metadata fields:

``` python
{
    "document_id": "doc-123",
    "department_id": "dept-it",
    "course_id": "course-ml",
    "document_type": "lecture",
    "academic_year": "2026-2027",
    "semester": 1,
    "page_number": 12,
    "section_title": "Supervised Learning",
    "language": "en"
}
```

Use persistent storage and backups. A logical collection strategy can be
chosen during implementation; a single shared collection with strict
metadata filters may be sufficient initially. Separate collections can
be introduced if isolation, scale, or operational requirements justify
them.

### 8.3 Database Responsibilities

  Data                                         Storage
  -------------------------------------------- ----------------------------
  Users, roles, departments, courses           PostgreSQL
  Document records and versions                PostgreSQL
  Chat sessions and messages                   PostgreSQL
  File metadata and processing status          PostgreSQL
  Chunk vectors and semantic-search metadata   ChromaDB
  Original PDFs and images                     Secure file/object storage

Do not treat ChromaDB as a replacement for PostgreSQL or as the only
copy of original files.

## 9. Quality Evaluation Engine

The quality engine compares official requirements with academic
evidence.

### Possible inputs

-   Course Specifications
-   Program Specifications
-   University Regulations
-   Quality Standards
-   Lectures
-   Tutorials
-   Assignments
-   Exams
-   Course and program reports

### Suggested workflow

1.  Select the department, program, course, and academic year.
2.  Retrieve the applicable quality criteria.
3.  Retrieve relevant academic documents and evidence.
4.  Compare each criterion against the retrieved evidence.
5.  Classify the result, for example:
    -   Evidence found
    -   Partial evidence
    -   No evidence found
    -   Requires human review
6.  Return explanations and exact source references.
7.  Generate a review report.

Example:

  Course requirement      Evidence result         Source
  ----------------------- ----------------------- -------------------------
  Supervised Learning     Evidence found          Lecture 2, page 12
  Unsupervised Learning   Evidence found          Lecture 3, page 8
  Model Evaluation        No evidence retrieved   Further review required

A missing search result does not prove that a requirement is absent from
the course. The system must distinguish "no evidence found" from
confirmed non-compliance. Quality staff must review important decisions.

## 10. Flutter Mobile Application

The mobile app is the main interface for students, instructors, and
authorized quality users.

### 10.1 Design Direction

Use a clean, modern, minimal black-and-white interface.

Suggested visual system:

-   White main background.
-   Black primary text and buttons.
-   Light-gray cards, borders, and secondary surfaces.
-   Clear typography and readable spacing.
-   Consistent icons.
-   Responsive layouts for different phone sizes.
-   Optional dark theme as a later enhancement.

The interface should feel like a modern AI chat application while
retaining university branding.

### 10.2 Login Screen

Required elements:

-   University logo or application mark.
-   Application name: Smart University Quality Assistant.
-   Email input.
-   Continue button.
-   Optional Google Sign-In.
-   University email support.
-   Clear validation and error messages.

Authentication flow:

1.  User enters an email address.
2.  Backend checks whether the account is authorized.
3.  Backend sends a one-time verification code.
4.  User enters the code.
5.  Backend verifies the code and returns access/refresh tokens.
6.  Flutter securely stores tokens and opens the application.

A Gmail address should not automatically grant access. The backend must
verify that the account is registered or otherwise authorized by the
university. Google Sign-In and email one-time-code login are separate
authentication methods and should be implemented explicitly.

### 10.3 Main Chat Screen

Required elements:

-   Application header.
-   Current conversation title.
-   Message list.
-   User and AI message bubbles.
-   Loading indicator while the answer is generated.
-   Text input field.
-   Send button.
-   Attachment button.
-   New-chat action.
-   Source references under AI answers.

The user should be able to ask about lectures, tutorials, sections,
assignments, exams, regulations, and quality documents according to
their permissions.

### 10.4 Chat History

Provide a history view with three recent conversations displayed as
quick-access items.

Requirements:

-   Show the three most recent chats.
-   Allow the user to open a previous chat.
-   Load the complete message history for the selected chat.
-   Load older conversations through a history list or pagination.
-   Create a new conversation.
-   Rename conversations where appropriate.
-   Delete conversations with confirmation.
-   Persist chat sessions and messages in PostgreSQL.

Example:

``` text
Chat History
├── Machine Learning Questions
├── University Regulations
└── Course Quality Analysis
```

The three-item limit applies to the quick-access display, not to the
total number of saved conversations.

### 10.5 Image and File Attachments

The chat composer should include an attachment action.

Image features:

-   Select an image from the device gallery.
-   Capture an image using the camera.
-   Preview before sending.
-   Remove an attachment before sending.
-   Support JPG, JPEG, PNG, and WebP.

PDF features:

-   Select and attach a PDF.
-   Preview file name and basic details.
-   Upload lecture notes, assignments, or other permitted documents.
-   Ask questions about an uploaded document.

Backend handling:

1.  Validate file type and size.
2.  Authenticate and authorize the upload.
3.  Store the file securely.
4.  Associate it with the user and chat session.
5.  Process it according to its purpose.
6.  Return upload and processing status.

A temporary chat attachment must not automatically become a permanent
shared university knowledge-base document. Only authorized
document-management actions should publish it to the shared knowledge
base.

Images can be processed with OCR or a vision-capable model when the
selected feature requires it.

### 10.6 Initial Mobile Screens

1.  Login Screen
2.  Email Verification Screen
3.  Main Chat Screen
4.  Chat History Screen
5.  Conversation Details
6.  Attachment Preview
7.  User Profile
8.  Settings

Document administration and quality-review screens can be added for
authorized roles in later iterations.

## 11. Suggested FastAPI Endpoints

### Authentication

``` http
POST /auth/request-code
POST /auth/verify-code
POST /auth/refresh
POST /auth/logout
```

### Chat

``` http
POST   /chat/sessions
GET    /chat/sessions
GET    /chat/sessions/{session_id}
POST   /chat/sessions/{session_id}/messages
PATCH  /chat/sessions/{session_id}
DELETE /chat/sessions/{session_id}
```

### Attachments

``` http
POST   /attachments/upload
GET    /attachments/{attachment_id}
DELETE /attachments/{attachment_id}
```

### Documents

``` http
POST   /documents/upload
GET    /documents
GET    /documents/{document_id}
DELETE /documents/{document_id}
POST   /documents/{document_id}/reprocess
GET    /documents/{document_id}/status
```

### Quality Evaluation

``` http
POST /quality/evaluations
GET  /quality/evaluations
GET  /quality/evaluations/{evaluation_id}
GET  /quality/evaluations/{evaluation_id}/report
```

Every endpoint must enforce authentication, authorization, input
validation, and appropriate error handling.

## 12. Suggested Project Structure

``` text
smart-university-quality-assistant/
│
├── backend/
│   ├── app/
│   │   ├── main.py
│   │   ├── api/
│   │   │   ├── auth.py
│   │   │   ├── chat.py
│   │   │   ├── documents.py
│   │   │   ├── attachments.py
│   │   │   └── quality.py
│   │   ├── core/
│   │   │   ├── config.py
│   │   │   └── security.py
│   │   ├── database/
│   │   │   ├── session.py
│   │   │   └── models/
│   │   ├── schemas/
│   │   ├── services/
│   │   │   ├── ingestion/
│   │   │   ├── embeddings/
│   │   │   ├── retrieval/
│   │   │   ├── rag/
│   │   │   └── quality/
│   │   └── utils/
│   ├── migrations/
│   ├── tests/
│   ├── requirements.txt
│   └── .env.example
│
├── mobile/
│   └── flutter_app/
│       ├── lib/
│       │   ├── main.dart
│       │   ├── core/
│       │   ├── models/
│       │   ├── services/
│       │   ├── screens/
│       │   ├── widgets/
│       │   └── providers/
│       └── pubspec.yaml
│
├── University_Data/
├── storage/
├── README.md
└── .gitignore
```

This is a suggested structure. The actual folders may be adapted to the
existing repository rather than duplicating files that are already
implemented.

## 13. Security and Reliability Requirements

-   Use HTTPS in deployed environments.
-   Hash passwords or one-time codes where applicable; never store
    plaintext credentials.
-   Keep API keys in environment variables or a secrets manager.
-   Never place Gemini API keys or database credentials inside Flutter.
-   Enforce role-based and department-based authorization in FastAPI.
-   Validate uploaded file types, sizes, and content.
-   Store files outside public web directories.
-   Prevent unauthorized cross-department retrieval.
-   Keep audit records for document uploads, deletion, and quality
    evaluations.
-   Back up PostgreSQL, original files, and ChromaDB data.
-   Track ingestion failures and support safe retries.
-   Do not expose internal file paths or sensitive metadata to mobile
    clients.

## 14. Testing and Evaluation

### Ingestion tests

-   Test normal text PDFs.
-   Test scanned PDFs requiring OCR.
-   Test Arabic and English files.
-   Test duplicate uploads.
-   Test changed document versions.
-   Test interrupted and resumed ingestion.
-   Verify that page numbers remain correct.

### RAG tests

-   Test questions with known answers.
-   Verify retrieved chunks and their relevance.
-   Verify citations and page references.
-   Test questions with no supporting evidence.
-   Test department permission filters.
-   Test Arabic and English queries.
-   Measure retrieval quality and answer faithfulness.

### Mobile tests

-   Test login and verification.
-   Test chat creation and message history.
-   Test reopening old conversations.
-   Test image and PDF uploads.
-   Test network errors and loading states.
-   Test access restrictions for different roles.

### Quality evaluation tests

-   Verify criterion-to-evidence matching.
-   Test partial and missing evidence.
-   Confirm that every finding has traceable sources.
-   Require human review for final quality decisions.

## 15. Recommended Implementation Phases

### Phase 1 --- Foundation

-   Set up FastAPI.
-   Configure PostgreSQL.
-   Define university, department, course, user, role, and document
    models.
-   Configure migrations and application settings.

### Phase 2 --- Ingestion Engine

-   Build recursive folder scanning.
-   Extract PDF text and page numbers.
-   Add OCR fallback.
-   Implement chunking and metadata.
-   Run local BGE-M3 embeddings.
-   Persist vectors in ChromaDB.
-   Add duplicate detection and incremental ingestion.

### Phase 3 --- RAG Question Answering

-   Implement query embeddings.
-   Implement metadata-filtered retrieval.
-   Add context construction and LLM integration.
-   Return answers with citations and page numbers.
-   Test grounding and access control.

### Phase 4 --- Flutter Mobile App

-   Build login and email verification screens.
-   Build the black-and-white chat interface.
-   Integrate FastAPI.
-   Add chat history and conversation persistence.
-   Add image and PDF attachments.

### Phase 5 --- Quality Evaluation

-   Model quality criteria.
-   Retrieve academic evidence.
-   Compare evidence with requirements.
-   Generate cited reports.
-   Add human review and approval workflow.

### Phase 6 --- Testing and Deployment

-   Test backend and mobile flows.
-   Evaluate retrieval and answer quality.
-   Configure secure deployment.
-   Add monitoring, backups, and logging.
-   Prepare project documentation and presentation.

## 16. Final Architecture Decision

The recommended design is:

**API-first RAG system with a persistent, incrementally updated
university knowledge base.**

-   Initial bulk ingestion prepares the existing university documents.
-   BGE-M3 creates and stores document embeddings.
-   ChromaDB keeps the persistent vector index.
-   PostgreSQL manages structured data, users, permissions, and chat
    history.
-   Each question is embedded and searched against the existing index.
-   Gemini receives only the retrieved context needed to generate an
    answer.
-   New PDFs are processed separately without reprocessing unchanged
    documents.
-   Flutter provides the mobile interface.
-   The quality engine compares academic evidence with official
    requirements and produces traceable findings.

The LLM is not automatically fine-tuned on every uploaded PDF. The
knowledge base is updated through ingestion and retrieval, which is the
intended approach for this project.
