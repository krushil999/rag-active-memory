# RAG with Active Memory & Dynamic Query Rewriting

An adaptive knowledge assistant that answers questions from your uploaded documents. It rewrites vague questions into explicit search plans, remembers your preferences across sessions, cites its sources, and asks for clarification instead of guessing when the evidence is weak.

> **Local-development only.** There is no sign-in. Each browser gets a local profile id (sent as the `X-User-Id` header) and every query is scoped to it, but that is **not** authentication. Do not expose the backend to the internet.

---

## What it does

| Feature | How it works |
|---|---|
| **RAG** | PDF, DOCX, TXT and Markdown files are extracted, split into overlapping chunks (page numbers kept), embedded, and stored in ChromaDB (cosine space, persisted on disk). |
| **Dynamic query rewriting** | Gemini turns the question plus recent conversation, relevant memories and your document list into a validated JSON plan: `rewritten_query`, `intent`, `resolved_references`, `time_constraints`, `metadata_filters`, `selected_document_ids`, `search_keywords`, `clarification_needed`. Every field is checked against real data before use; invalid output falls back to the original question. |
| **Long-term memory** | Mem0 Platform when `MEMORY_PROVIDER=mem0` and a key is set, otherwise a local SQLite + embedding store. Facts are extracted only from messages that look like durable statements ("I prefer…", "I'm working on…"), secrets are refused, near-duplicates are skipped. |
| **Metadata-aware retrieval** | Filters by document, type, page and upload date are built from a whitelist and always include the owner id. |
| **Retrieval retries** | Weak retrieval (judged on cosine similarity and keyword coverage) triggers up to `MAX_RETRIEVAL_RETRIES` rephrased searches. Every attempt is recorded. |
| **Grounded answers + citations** | The model sees excerpts labelled S1, S2… and cites them. The server maps labels back to real chunks (`[Doc.pdf, page 4]` or `[notes.md, chunk 12]`) and strips any label that was not retrieved. |
| **Confidence fallback** | A heuristic score (0–100, **not** a calibrated probability) combines retrieval strength, claim coverage, lexical support, the model's own sufficiency judgement, contradictions and invalid citations. It decides: answer, answer with caveat, retry, or clarify. |
| **Prompt-injection safeguards** | Documents, memories and history are wrapped in delimited data blocks, delimiter look-alikes are neutralised, the system prompt marks them as untrusted, and no secrets are ever placed in prompts. These reduce risk; they cannot eliminate it. |
| **Inspectable responses** | Each answer has a "How I found this answer" panel: steps, rewrite plan, memories used, every retrieval attempt, retrieved chunks with similarity, and warnings. |

---

## Folder structure

```
rag-active-memory/
├── README.md
├── .gitignore
├── docs/DEMO.md                    Demo questions for the sample data
├── backend/
│   ├── .env.example                Copy to .env
│   ├── requirements.txt
│   ├── pytest.ini
│   ├── app/
│   │   ├── main.py                 FastAPI app, CORS, error handlers
│   │   ├── config.py               Environment settings
│   │   ├── database.py, models.py  SQLAlchemy (users, conversations, messages, documents, memories, settings)
│   │   ├── schemas.py              API request/response models
│   │   ├── security.py             Local profile ids, rate limiting, safe paths
│   │   ├── state.py                Service container
│   │   ├── api/                    chat, conversations, documents, memories, system (health, dashboard, settings, diagnostics)
│   │   └── services/
│   │       ├── extraction.py       PDF/DOCX/TXT/MD text extraction with content validation
│   │       ├── chunking.py         Overlapping, page-aware chunks
│   │       ├── embeddings.py       Sentence Transformers / Gemini / hash (tests)
│   │       ├── vector_store.py     ChromaDB wrapper (distance → similarity)
│   │       ├── llm.py              Gemini provider (Google Gen AI SDK) + mock
│   │       ├── prompts.py          All prompts, delimiter neutralisation
│   │       ├── query_rewriter.py   Structured rewrite + validation + fallback
│   │       ├── retrieval.py        Filters, dedupe, retrieval-quality evaluation
│   │       ├── citations.py        [S1] → [Doc, page N]
│   │       ├── confidence.py       Heuristic confidence and decision
│   │       ├── pipeline.py         The 10-stage chat pipeline
│   │       ├── documents.py        Upload, index, re-index, delete everywhere
│   │       ├── settings_service.py Validated runtime settings
│   │       └── memory/             base, local_provider, mem0_provider, service
│   ├── scripts/make_sample_data.py Generates the sample knowledge base
│   ├── sample_data/                4 original demo files (PDF, DOCX, TXT, MD)
│   └── tests/                      43 automated tests (mocked LLM, no API calls)
└── frontend/
    ├── .env.example
    ├── package.json, vite.config.ts
    └── src/
        ├── lib/                    api.ts, types.ts, format.ts
        ├── components/             Layout, Composer, ChatMessage, AnswerDetails, FileUploader, ConfirmDialog, Toast, ...
        └── pages/                  Dashboard, Chat, Documents, Memory, Settings
```

---

## Setup on Windows (PowerShell)

### 1. Install the tools

1. **Python 3.11, 3.12 or 3.13** from <https://www.python.org/downloads/>. On the first installer screen tick **"Add python.exe to PATH"**.
2. **Node.js 20 LTS or newer** from <https://nodejs.org/>.
3. Open a **new** PowerShell window and check:

```powershell
python --version
node --version
npm --version
```

### 2. Get a Gemini API key

1. Go to <https://aistudio.google.com/apikey> and sign in.
2. Click **Create API key** and copy it. Keep it private.

> The free tier has small daily limits per model (about 20 requests per day per model for new keys at the time of writing). Each chat turn uses 2 Gemini requests (rewrite + answer), plus 1 when you state a preference. When the selected model is overloaded or out of quota, the backend automatically tries the models in `GEMINI_FALLBACK_MODELS`.

### 3. Backend

```powershell
cd rag-active-memory\backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

If PowerShell says running scripts is disabled, run this once and try again:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

Install dependencies (this downloads PyTorch for Sentence Transformers and can take several minutes):

```powershell
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Create your environment file and add your key:

```powershell
Copy-Item .env.example .env
notepad .env
```

In Notepad, replace `your-gemini-api-key-here` with your key and save. Do not put the key anywhere else.

Start the backend (the database, upload folder and ChromaDB collection are created automatically on first start):

```powershell
uvicorn app.main:app --reload --port 8000
```

Check <http://127.0.0.1:8000/api/health>. Interactive API docs are at <http://127.0.0.1:8000/docs>.

The first document upload downloads the local embedding model `all-MiniLM-L6-v2` (about 90 MB) from Hugging Face. If that download is blocked on your network, set `EMBEDDING_PROVIDER=gemini` in `.env`, set `RETRIEVAL_THRESHOLD=0.6`, and restart.

### 4. Frontend (second PowerShell window)

```powershell
cd rag-active-memory\frontend
npm install
npm run dev
```

Open <http://localhost:5173>. The Vite dev server forwards `/api` to the backend, so no extra configuration is needed.

### 5. First run

1. **Documents** page: drag in `backend\sample_data\nimbus_architecture.pdf` (or your own PDF). Wait until its status is **indexed**.
2. **Chat** page: ask *"How many requests per hour can anonymous clients make to the forecast API?"* You should get an answer citing `[nimbus_architecture.pdf, page 3]`.
3. Test rewriting: follow up with *"And with a token?"* and open **How I found this answer** to see the rewritten query.
4. Test memory: say *"I prefer answers as short bullet points."* Open **Memory** to see the saved preference, then start a **New conversation** and ask anything; the answer uses bullet points and shows **Memory used**.
5. See `docs/DEMO.md` for more demo questions.

### Optional: Mem0 Platform

1. Create an account at <https://app.mem0.ai> and copy an API key.
2. In `backend\.env` set `MEMORY_PROVIDER=mem0` and `MEM0_API_KEY=...`, then restart the backend.
3. The Memory page and dashboard show which provider is active. If Mem0 cannot connect, the app says so and uses local memory instead; it never pretends Mem0 is connected.

---

## Environment variables (`backend/.env`)

| Variable | Default | Notes |
|---|---|---|
| `GEMINI_API_KEY` | – | **Required for chat.** Server-side only. |
| `GEMINI_MODEL` | `gemini-3.5-flash` | Default model. |
| `GEMINI_FALLBACK_MODELS` | `gemini-3.5-flash-lite,gemini-3.1-flash-lite` | Tried when the model returns 429/503. |
| `GEMINI_ALLOWED_MODELS` | 3.5-flash, 3.5-flash-lite, 3.8-flash, 3.1-flash-lite | What the Settings page may select. |
| `EMBEDDING_PROVIDER` | `sentence_transformers` | or `gemini`. |
| `EMBEDDING_MODEL` | `sentence-transformers/all-MiniLM-L6-v2` | Local model. |
| `GEMINI_EMBEDDING_MODEL` | `gemini-embedding-001` | Used when provider is `gemini`. |
| `MEMORY_PROVIDER` | `local` | or `mem0`. |
| `MEM0_API_KEY` | – | Needed for `mem0`. |
| `DATABASE_URL` | `sqlite:///./data/app.db` | |
| `CHROMA_PERSIST_DIRECTORY` | `./data/chroma` | |
| `UPLOAD_DIRECTORY` | `./data/uploads` | Files are stored under random names. |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | |
| `MAX_UPLOAD_SIZE_MB` | `20` | |
| `RETRIEVAL_TOP_K` | `5` | |
| `RETRIEVAL_THRESHOLD` | `0.35` | Minimum cosine similarity. Use about `0.6` with Gemini embeddings. |
| `CONFIDENCE_THRESHOLD` | `60` | Heuristic score boundary. |
| `MAX_RETRIEVAL_RETRIES` | `2` | 0–3. |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` | `900` / `150` | Characters. |
| `CHAT_RATE_LIMIT_PER_MINUTE` / `UPLOAD_RATE_LIMIT_PER_MINUTE` | `20` / `10` | Per profile. |

Retrieval and feature settings can also be changed on the Settings page; those changes are validated and stored in SQLite. Keys, paths and providers can only be changed in `.env`.

---

## Running the tests

```powershell
cd rag-active-memory\backend
.\.venv\Scripts\Activate.ps1
python -m pytest
```

The suite uses a mocked LLM and deterministic hash embeddings, so it needs no API key and makes no network calls. It covers: text extraction, chunking and metadata, structured rewriting, invalid-rewrite fallback, metadata-aware retrieval, citation formatting, low-confidence fallback, clarification, memory storage and retrieval, memory disabled, document deletion with vector cleanup, conversation persistence across a simulated restart, API validation and errors, cross-profile isolation, prompt-injection containment, settings validation, and rate limiting.

Frontend type-check and production build:

```powershell
cd rag-active-memory\frontend
npm run build
```

---

## API overview

All endpoints are under `/api` and documented at `/docs`. Errors use one shape: `{"error": {"code": "...", "message": "...", "details": [...]}}`.

`GET /health` · `GET /dashboard/stats` · `POST /chat` · `GET|POST /conversations` · `GET|PATCH|DELETE /conversations/{id}` · `POST /documents/upload` · `GET /documents` · `GET|DELETE /documents/{id}` · `POST /documents/{id}/reindex` · `GET|POST /memories` · `PATCH|DELETE /memories/{id}` · `DELETE /memories?confirm=true` · `GET|PATCH /settings` · `GET /diagnostics`

List endpoints accept `page` and `page_size` (max 100).

---

## Common problems

| Problem | Fix |
|---|---|
| `Activate.ps1 cannot be loaded` | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` |
| `pip install` fails building a package | Make sure you use 64-bit Python 3.11–3.13, then `python -m pip install --upgrade pip` and retry. |
| Chat says *AI provider is not configured* | `GEMINI_API_KEY` is missing from `backend\.env`. Restart the backend after editing. |
| *model … is no longer available to new users* | Pick a newer model in Settings, or change `GEMINI_MODEL`. |
| *You exceeded your current quota* | Free-tier daily limit reached. Wait, choose another model in Settings, or enable billing. |
| *This model is currently experiencing high demand* | Temporary. The backend already tries fallback models; retry in a minute. |
| Document stuck as **failed** with an embedding error | The embedding model could not download. Check your connection or switch to `EMBEDDING_PROVIDER=gemini`, restart, then click Retry on the document. |
| After changing the embedding provider, old documents aren't found | Each embedding model has its own collection. Click Re-index on each document. |
| *Cannot reach the backend* in the browser | Start the backend on port 8000 before the frontend. |
| Port already in use | Use `--port 8001` for uvicorn and start Vite with `$env:VITE_BACKEND_URL="http://127.0.0.1:8001"; npm run dev`. |
| Scanned PDF shows "No extractable text" | OCR is not included. Use a PDF with selectable text. |

---

## Security notes

- Secrets live only in `backend/.env` (ignored by git). The settings API never returns them.
- Uploads: extension allow-list, magic-number/structure checks, size limit, random storage names, path-traversal protection. Files are parsed, never executed.
- Every document, conversation, chunk and memory query is filtered by owner. Another profile's ids return 404.
- The rewriting model only proposes a plan; it cannot run queries, SQL, shell commands or tools.
- Chat and upload endpoints are rate-limited per profile (in memory).
- Logs never include document text or keys.
- **Not production-ready:** there is no real authentication. Add proper auth (for example OAuth or session login) and HTTPS before any shared deployment.

## Known limitations

- No streaming: answers appear when complete, with a step-by-step loading indicator.
- The confidence score is a heuristic, not a calibrated probability.
- Prompt-injection defences reduce risk but cannot guarantee a model will never follow injected text.
- DOCX, TXT and Markdown have no page numbers, so they are cited by chunk.
- No OCR for scanned PDFs.
- Mem0 integration follows the official `mem0ai` 2.x SDK but has not been tested against a live Mem0 account in this build.
- Rate limiting and settings caching are per process (fine for one local backend).
