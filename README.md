# AI PR Review Bot

Reviews pull requests with an LLM: flags security issues, suggests improvements, and posts inline
comments + a check run back to GitHub.

## How it's wired up

GitHub calls this service directly via a repo (or org) webhook — no GitHub Actions workflow file
needed in the repos being reviewed:

```
PR opened/updated on GitHub
        |
        v
GitHub webhook --(signed POST)--> FastAPI /webhook/github
        |
        v
BackgroundTask: fetch diff -> OpenAI review -> store in Postgres -> post review + check run to GitHub
```

This is simpler to operate than having every repo carry its own Actions workflow that calls the
service — one webhook, works across every repo it's attached to. If you'd rather trigger from an
Actions workflow instead (e.g. to reuse repo-level secrets or run inside a self-hosted runner),
the `process_review` / `GitHubClient` logic in `app/` doesn't change — only `main.py`'s trigger
point would.

**Known V1 limitation:** reviews run as a FastAPI `BackgroundTask` in the same process as the
webhook handler. That's fine for moderate PR volume, but a process restart mid-review will lose
that job, and it doesn't scale across multiple app instances. When you outgrow that, swap
`background_tasks.add_task(process_review, review.id)` in `app/main.py` for a real queue
(Redis + RQ, or Celery) — `process_review(review_id)` in `app/worker.py` is already written as a
standalone job function so the swap is mechanical.

## Setup

### 1. Prerequisites

- Python 3.12+
- Postgres (or use the provided `docker-compose.yml`)
- A GitHub personal access token (or GitHub App token) with `pull_requests: write` and
  `checks: write` on the repos you want reviewed
- An OpenAI API key

### 2. Install

```bash
cp .env.example .env       # fill in GITHUB_TOKEN, GITHUB_WEBHOOK_SECRET, OPENAI_API_KEY
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
docker compose up -d db    # or point DATABASE_URL at an existing Postgres
uvicorn app.main:app --reload
```

Tables are auto-created on startup for dev (`init_models()` in `app/db.py`). For production, run
`migrations/001_init.sql` against your database instead and remove the `init_models()` call.

### 3. Expose the service and configure the webhook

For local dev, expose port 8000 with a tunnel (ngrok, Cloudflare Tunnel, etc). Then, on the repo
(or org) you want reviewed:

1. Settings → Webhooks → Add webhook
2. Payload URL: `https://<your-host>/webhook/github`
3. Content type: `application/json`
4. Secret: same value as `GITHUB_WEBHOOK_SECRET`
5. Events: select **Pull requests** only
6. Save

Open or update a PR and you should see a review + check run appear within a few seconds to a
minute, depending on diff size.

### 4. Run tests / lint

```bash
pytest -q
ruff check .
```

## Project layout

```
app/
  main.py            FastAPI app, webhook endpoint, signature verification
  config.py           Settings (env-driven)
  db.py                Async SQLAlchemy engine/session
  models.py            Repo / Review / Finding / Usage tables
  schemas.py            Pydantic schemas for webhook payload + LLM output
  github_client.py     GitHub REST API wrapper (fetch diff, post review, post check run)
  reviewer.py           OpenAI prompt + call + JSON parsing
  worker.py             Ties it together: fetch -> review -> persist -> post back
migrations/001_init.sql Hand-written SQL schema for production deploys
tests/                  Signature verification tests
.github/workflows/ci.yml Lint + test on push/PR to this repo
```

## Configuration knobs (`app/config.py`)

- `ignored_path_patterns` — glob patterns skipped during review (lockfiles, dist/, migrations/, …)
- `max_files_per_review` — cap per PR to control cost/latency on huge diffs
- `max_diff_chars_per_chunk` — per-file diff truncation before sending to the LLM
- `reviewable_actions` — which PR webhook actions trigger a review (default: opened, synchronize, reopened)
- `openai_model` — swap in a stronger/cheaper model as needed

## Security notes already built in

- Every webhook request's `X-Hub-Signature-256` is verified with `hmac.compare_digest` before any
  processing happens.
- The system prompt treats diff content as untrusted and instructs the model to flag embedded
  instructions as a `prompt-injection-attempt` finding rather than follow them.
- Findings are written to Postgres before being posted to GitHub, so a failed GitHub API call
  doesn't lose the review (status is recorded as `failed` with the error for retry/debugging).

## Next steps worth considering

- Swap the in-process `BackgroundTasks` for Redis/RQ or Celery once volume grows
- Per-repo config (severity thresholds, custom ignore lists) via `repos.config_json`
- Retry/backoff around the OpenAI and GitHub calls
- Slack/Teams notification on `failed` reviews
