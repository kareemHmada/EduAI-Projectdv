# AI/RAG Current Setup (captured)

This file records the **actual current configuration** (Step 10 / diagnosis baseline) before making model or retrieval changes.

## LLM
- Provider (OpenAI-compatible): `openai`
- Base URL: `https://api.groq.com/openai/v1`
- Model: `openai/gpt-oss-120b`
- Temperature: `0.1`
- Max tokens: `1500`
- Timeout: `60s`
- Streaming: enabled (SSE endpoint `/chat/ask/stream`; JSON `/chat/ask` remains)

## Embeddings
- Provider: `bge-m3`
- Model: `BAAI/bge-m3`
- Note: `hashing` exists only as a non-semantic offline fallback for tests/dev.

## Vector store
- Provider: `chroma`
- Collection: `university_chunks`
- Persist dir: `./chroma_db`

## Chunking / ingestion
- Chunk size: `800` chars, overlap: `120`
- DOCX logical page size: `3000` chars
- Chunks never cross page boundaries; document/page/chunk IDs and page numbers are stored.
- Only `indexed` documents are used for answers.

## Retrieval (RAG)
- `top_k`: `5`
- `min_relevance`: `0.45` (BGE-M3 calibrated; use ~0.35 only for hashing fallback)
- Hybrid search: enabled (semantic Chroma + lexical PostgreSQL keyword/term match)
- Fusion: Reciprocal Rank Fusion (`rrf_k=60`, lexical weight 0.8)
- Reranking: enabled (lightweight offline reranker: semantic + lexical + coverage + title/phrase + follow-up history bonus; page-diverse selection)
- Lexical candidates: `200`
- Max context chars: `6000`
- Follow-up context chars: `1200`

## Conversation memory
- Stored in DB tables: `conversations`, `messages`, `message_sources` (SQLite default; PostgreSQL supported via `DATABASE_URL`).
- Ownership enforced: users can only access their own conversations/messages.
- History passed to prompt: last `10` messages, budget `4000` chars (tail-preserving truncation).
- Follow-up query preparation uses recent conversation context for retrieval.

## Security / permissions (applied in backend)
- Auth: passwordless OTP -> JWT access + refresh tokens.
- RBAC roles: `student`, `instructor` (doctor dashboard), `teaching_assistant`, `quality`, `admin`.
- Permission checks applied on protected endpoints AND during retrieval (Chroma filter + SQL visibility + document access check).
- Similarity scores are internal ranking signals only; UI shows document title + page citations, not confidence %.

## Known diagnosis / next-step checklist
- Collect real failing Q&A examples (question, bad answer, retrieved chunks, expected source/page).
- Run retrieval evaluation separately from answer evaluation (`data/evaluation/sample_eval.jsonl`).
- Only change LLM/retrieval settings after measuring the failing stage.
