# SAP VA01 Report Analysis & Troubleshooting Assistant

FastAPI backend for uploading SAP VA01 execution reports, extracting their content and steps, retrieving report-specific and built-in SAP knowledge, and producing structured troubleshooting analyses.

## Requirements

- Python 3.11 or newer
- Ollama running locally or at a configured HTTP(S) endpoint
- An Ollama chat model and embedding model available to that Ollama instance

The default settings use `llama3.2` for chat and `nomic-embed-text` for embeddings. For example, when using the Ollama CLI:

```powershell
ollama pull llama3.2
ollama pull nomic-embed-text
```

## Setup and run

From the project root, create and activate a virtual environment, then install the dependencies:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Copy `.env.example` to `.env` and adjust settings as needed. Start the API with:

```powershell
uvicorn app.main:app --reload
```

The service is available at `http://localhost:8000`. Interactive API documentation is available at `http://localhost:8000/docs`.

### React frontend

In a second terminal, install and start the React application:

```powershell
Set-Location frontend
npm install
npm run dev
```

Open `http://localhost:5173`. The frontend uses `http://localhost:8000` by
default; set `VITE_API_BASE_URL` in `frontend/.env.local` to override it. The
backend's `SAP_VA01_ALLOWED_ORIGINS` must include the frontend origin.

## Configuration

Settings use the `SAP_VA01_` environment-variable prefix. The `.env.example` file lists the main application settings.

| Setting | Default | Purpose |
| --- | --- | --- |
| `SAP_VA01_APP_NAME` | `AI SAP VA01 Report Analysis & Troubleshooting Assistant` | FastAPI application title |
| `SAP_VA01_ENVIRONMENT` | `development` | Environment label used in logs |
| `SAP_VA01_ALLOWED_ORIGINS` | `["http://localhost:5173"]` | Explicit HTTP(S) origins allowed by CORS |
| `SAP_VA01_LOG_LEVEL` | `INFO` | Application log level |
| `SAP_VA01_UPLOAD_DIR` | `uploads` | Directory for uploaded reports |
| `SAP_VA01_MAX_UPLOAD_SIZE_BYTES` | `10485760` | Maximum upload size (10 MiB) |
| `SAP_VA01_LLM_BASE_URL` | `http://localhost:11434` | Ollama endpoint |
| `SAP_VA01_LLM_MODEL` | `llama3.2` | Chat model name |
| `SAP_VA01_LLM_TIMEOUT_SECONDS` | `300` | Per-request timeout for chat generation |
| `SAP_VA01_EMBEDDING_MODEL` | `nomic-embed-text` | Ollama embedding model name |
| `SAP_VA01_EMBEDDING_TIMEOUT_SECONDS` | `120` | Embedding request timeout |

The settings model also declares `SAP_VA01_LLM_API_KEY` and `SAP_VA01_RAG_TOP_K`. Retrieval requests default to 5 results and the query endpoint allows `top_k` values from 1 through 50. Do not commit `.env` or credentials.

## RAG flow

The RAG implementation uses LangChain Core’s `InMemoryVectorStore` for in-process vector storage and similarity scoring. The application supplies LangChain with its existing Ollama embedding provider; it does not use LangChain’s LLM or Ollama integrations.

1. Uploaded HTML is parsed into section-aware documents. VA01 execution steps are also added as report documents.
2. Documents are split into word-based chunks with overlap. Uploaded reports use 800-word chunks with 120 words of overlap; built-in SAP knowledge uses 500-word chunks with 50 words of overlap.
3. Chunks and their metadata are added to LangChain’s in-memory vector store. Embeddings are generated through Ollama’s `/api/embed` API.
4. Retrieval embeds the query and searches by vector similarity. Scope filtering keeps built-in shared SAP knowledge separate from uploaded reports:
   - **Report scope:** only chunks from the requested report.
   - **Shared scope:** only application-owned SAP VA01 knowledge.
   - **All scope:** shared knowledge and, when specified, only the requested report (not other uploaded reports).
5. Report re-ingestion replaces that report’s existing chunks while preserving shared knowledge and other reports.
6. Report analysis retrieves report evidence and SAP knowledge, sends one step per chat-model request to keep prompts bounded, combines the responses, and validates the structured analyses before returning them in report order. The timeout applies separately to each step request.

The vector store exists only in the running process. It is created on the first ingestion, retrieval, or analysis request and is rebuilt when the process restarts; uploaded HTML files remain in the configured upload directory.

## API overview

All routes are available through the OpenAPI docs at `/docs`.

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/health` or `/health/live` | Liveness check |
| `GET` | `/ready` | Checks report storage readiness |
| `POST` | `/api/reports/upload` | Upload an HTML report; returns a generated `report_id` |
| `POST` | `/api/reports/{report_id}/parse` | Parse report content and extract VA01 steps |
| `POST` | `/api/reports/{report_id}/steps` | Extract VA01 steps |
| `POST` | `/api/retrieval/ingest/{report_id}` | Index a saved report into the RAG store |
| `POST` | `/api/retrieval/query` | Search indexed report/shared knowledge |
| `POST` | `/api/reports/{report_id}/analyze` | Retrieve evidence and return a structured analysis for each extracted step |
| `POST` | `/api/reports/{report_id}/analyze/stream` | Stream LLM output as Server-Sent Events, followed by the validated structured analysis |

### Example workflow

Upload a report:

```powershell
curl.exe -X POST http://localhost:8000/api/reports/upload `
  -F "file=@report.html;type=text/html"
```

Use the returned `report_id` to index it:

```powershell
curl.exe -X POST http://localhost:8000/api/retrieval/ingest/REPORT_ID
```

Query the index (the `report_id` field is optional):

```powershell
curl.exe -X POST http://localhost:8000/api/retrieval/query `
  -H "Content-Type: application/json" `
  -d '{"query":"requested delivery date","report_id":"REPORT_ID","top_k":5}'
```

Run the complete step-by-step analysis:

```powershell
curl.exe -X POST http://localhost:8000/api/reports/REPORT_ID/analyze
```

Stream the analysis as Server-Sent Events:

```powershell
curl.exe -N -X POST http://localhost:8000/api/reports/REPORT_ID/analyze/stream
```

The stream emits `status`, `token`, `done`, or `error` events. Status events
indicate the current phase (report reading, evidence retrieval, or LLM batch
generation). Each `token` event contains only a generated plain-text chunk;
it does not include the model's JSON structure. The `done` event signals
completion and includes the report ID and status, but not a duplicate analysis
payload. Use the non-streaming endpoint when the structured JSON response is
needed. Keep `curl.exe -N` enabled when testing; API documentation consoles
and some HTTP clients buffer streaming responses. For browser clients,
consume the POST response body with `fetch()` and parse events incrementally
from its `ReadableStream`; the browser `EventSource` API cannot issue POST
requests.

Report IDs are 32-character lowercase hexadecimal strings returned by the upload endpoint. The report query accepts a non-empty query of up to 4,000 characters and `top_k` from 1 to 50.

## Development and tests

Install the test dependencies and run the test suite:

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest
```

The RAG tests can be run independently with:

```powershell
python -m pytest tests/test_rag.py
```

The current full test suite has a pre-existing collection error: `tests/test_analysis.py` imports `AnalysisService`, which is not defined in `app/services/analysis.py`. The RAG tests can still be run independently as shown above.
