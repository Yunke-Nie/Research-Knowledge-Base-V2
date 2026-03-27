# Repository Guidelines

### 修改代码以及回复原则

1. 代码风格简洁
2. 保证修改后不影响原来其他功能
3. 在项目中新建立一个debug.md,记录代码调试的问题和解决方法（收到最终解决才将其记录）
4. 在回复的时候必须使用中文回复


## Project Structure & Module Organization
- `src/`: Vite/React UI; `api/chat.ts` wraps HTTP calls to the backend; `components/` holds Radix-based widgets for chat panes, drawers, and knowledge base management; `styles/` and `types/` keep shared Tailwind/CSS variables and TS types.
- `backend/`: FastAPI + LangChain service (`main.py`, `start.py`) with processors (`pdf_processor.py`, `image_processor.py`, `audio_processor.py`), orchestration (`task_manager.py`), and vector persistence (`vector_store_manager.py`, `vector_stores/`); runtime logs live under `backend/logs/`.
- `test_data/` contains sample PDFs/images for OCR and vector tests; `results/` stores experiment outputs; root `config.py` and `requirements.txt` define defaults used by CLI scripts.

## Build, Test, and Development Commands
Frontend (run in repo root):
```
npm install
npm run dev         # Vite dev server on http://localhost:5173
npm run build       # tsc + production bundle
npm run lint        # ESLint for TS/TSX
npm run preview     # serve dist/ locally
```
Backend:
```
cd backend
pip install -r requirements.txt
python start.py                               # uvicorn main:app on localhost:8030
python -m uvicorn main:app --reload --port 8030  # hot reload during development
```

## Coding Style & Naming Conventions
- TypeScript: 2-space indent; camelCase for props/state; keep localized component filenames as-is; prefer functional components with hooks; reuse primitives in `components/ui` before adding new ones.
- Python: follow PEP 8 with type hints; snake_case modules/functions; document public functions/classes; log via `loguru`; load settings through `env_config.py` or `config.py` instead of hard-coding.
- Lint/format: run `npm run lint` before committing UI changes; for backend, mirror existing 4-space indentation and keep imports grouped stdlib/third-party/local.

## Testing Guidelines
- Backend smoke tests (server must be running): `python backend/test_client.py`, `python backend/test_multimodal.py`, or `python backend/test_vector_store.py --base-url http://localhost:8030 --pdf-path "test_data/Aligning Cyber Space with Physical World.pdf"`; they cover chat, multimodal uploads, and vector store CRUD.
- Add new tests beside existing `backend/test_*.py`; use fixtures from `test_data/` or place small sanitized samples there; avoid committing generated embeddings under `backend/vector_stores/` unless required.
- UI changes: run `npm run dev` and manually verify chat flows, uploads, and knowledge base management; capture screenshots for pull requests.

## Commit & Pull Request Guidelines
- No git history is bundled; default to concise, imperative subjects or Conventional Commit prefixes (`feat:`, `fix:`, `chore:`); keep scope small per commit.
- PRs should include a short summary, linked issue/requirement, setup steps, test commands with results, API request/response samples, and screenshots for UI changes; note any backward-incompatible interface changes.

## Security & Configuration Tips
- Keep secrets in `.env` (`OPENAI_API_KEY`, `OPENAI_BASE_URL`, `HOST`, `PORT`, `DEBUG`, `LOG_LEVEL`); never commit `.env`, logs with keys, or raw API responses.
- Vector store artifacts (`backend/vector_stores/`), logs, figures, and comparison outputs can be large; exclude unless intentionally shared.
- Validate and sanitize user files before running processors; strip sensitive data from anything placed in `test_data/` or `results/`.
