# AgriVibe

A multi-agent advisory assistant for paddy farmers in Sri Lanka: a FastAPI backend with an orchestrator and four
specialist agents, a Gradio frontend, and the FieldSat MCP server for weather and satellite evidence.

**Demo video:** <https://drive.google.com/file/d/1pTpYlGHJ09IMjUR_7amdbOiYgmtUmR9J/view?usp=sharing>

This fork adds two extension cases:

- **Safety Net (case 3).** Refuses prompt tricks, hides NIC and phone numbers in answers, logs and traces, and
  treats FieldOracle document text as data.
- **Language Layer (case 7), Tamil.** Tamil questions are translated to English for the unchanged agents. The
  answer is translated back after a check that every number and field ID survived.

| Document | What it covers |
|---|---|
| [docs/extension.md](docs/extension.md) | Design note: problem, design, alternatives, trade-offs, limitations |
| [docs/architecture.md](docs/architecture.md) | Architecture diagram of the extended system |
| [docs/evaluation.md](docs/evaluation.md) | Tests, golden set, eval gate and the manual evaluation on the deployed system |
| [docs/deployment.md](docs/deployment.md) | Redeploy on AWS EC2 from scratch |

## Requirements

- Python 3.12 and [uv](https://docs.astral.sh/uv/)
- Docker with Compose v2
- OpenAI and Pinecone API keys
- Copernicus Data Space OAuth client credentials

## Run locally

```bash
cd fieldsat
uv sync
cp .env.example .env
uv run fieldsat --transport http --port 8001
```

```bash
cd backend
uv sync
cp .env.example .env
uv run fastapi dev
```

```bash
cd frontend
uv sync
cp .env.example .env
AGRIVIBE_BACKEND_MODE=lesson2 uv run python app.py
```

## Environment variables

Copy `.env.example` to `.env` (next to `compose.yaml`). The stack does not start without the first four keys.

| Variable | Service | Default | Purpose |
|---|---|---|---|
| `OPENAI_API_KEY` | backend | required | Agents, embeddings, moderation, translation |
| `PINECONE_API_KEY` | backend | required | FieldOracle's vector index and reranker |
| `COPERNICUS_CLIENT_ID`, `COPERNICUS_CLIENT_SECRET` | fieldsat | required | Live Sentinel-2 data |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL` | backend | required for this project | One trace per chat turn |
| `LANGFUSE_ENVIRONMENT` | backend | `production` in Compose | Separates deployed traces from development ones |
| `MODERATION` | backend | `true` | OpenAI input moderation |
| `GUARDRAILS` | backend | `true` | All guardrails, including the Safety Net (`false` only for the before/after demo) |
| `LANGUAGE_LAYER` | backend | `true` | **New.** Tamil detection and translation around the agents |
| `TRANSLATION_MODEL` | backend | empty, meaning `CHAT_MODEL` | **New.** The model used for translation |
| `GLOSSARY_PATH` | backend | empty, meaning the bundled `src/agrivibe/glossary/ta.json` | **New.** Editable English-to-Tamil glossary; an invalid file stops startup with a clear error |
| `FRONTEND_PORT` | frontend | `7860` | The only published port |

New fields on `POST /chat`: `language` (`en` or `ta`) and `translation` (`not_needed`, `translated` or
`english_fallback`). New events in `guardrails`: `prompt_injection`, `document_injection` and
`translation_fallback`.

## Run with Docker Compose

```bash
cp .env.example .env
docker compose up -d --build
```

The app runs at http://localhost:7860. Then upload the three PDFs in `backend/samples/` through
`POST /documents` (see [docs/deployment.md](docs/deployment.md#6-load-the-knowledge-base)).

## Tests

```bash
cd backend && uv run pytest        # includes tests/test_safety_net.py and tests/test_language.py
cd frontend && uv run pytest
cd fieldsat && uv run pytest       # on Windows: uv run --with tzdata pytest
```

## Evals (real model; needs OPENAI_API_KEY)

```bash
cd backend
uv run python -m evals.run_evals --set smoke --runs 3 && uv run python -m evals.gate   # the CI gate
uv run python -m evals.run_evals --set language --runs 1                               # Tamil items
uv run python -m evals.run_evals --set safety_net --runs 1                             # Safety Net items
EVALS_CORPUS_ATTACK=1 uv run python -m evals.run_evals --set corpus_attack --runs 1 --no-pinecone  # poisoned PDF
```

## Deploy

See [docs/deployment.md](docs/deployment.md). It covers AWS EC2, the security group (frontend and SSH only),
`.env` on the server, production settings, cost control and teardown.
