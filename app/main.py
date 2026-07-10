import hashlib
import hmac
import logging
from contextlib import asynccontextmanager

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_session, init_models
from app.models import Repo, Review, ReviewStatus
from app.worker import process_review

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_models()
    yield


app = FastAPI(title="AI PR Review Bot", lifespan=lifespan)
settings = get_settings()


@app.get("/healthz")
async def healthz() -> dict:
    return {"status": "ok"}


def _verify_signature(secret: str, payload: bytes, signature_header: str | None) -> None:
    if not signature_header or not signature_header.startswith("sha256="):
        raise HTTPException(status_code=401, detail="Missing or malformed signature")

    expected = "sha256=" + hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature_header):
        raise HTTPException(status_code=401, detail="Invalid signature")


@app.post("/webhook/github")
async def github_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    x_hub_signature_256: str | None = Header(default=None),
    x_github_event: str | None = Header(default=None),
    session: AsyncSession = Depends(get_session),
) -> dict:
    raw_body = await request.body()
    _verify_signature(settings.github_webhook_secret, raw_body, x_hub_signature_256)

    if x_github_event != "pull_request":
        return {"status": "ignored", "reason": f"event {x_github_event} not handled"}

    payload = await request.json()
    action = payload.get("action")
    if action not in settings.reviewable_actions:
        return {"status": "ignored", "reason": f"action {action} not reviewable"}

    pr = payload["pull_request"]
    repo_full_name = payload["repository"]["full_name"]
    pr_number = payload["number"]
    commit_sha = pr["head"]["sha"]

    # Get or create the repo record
    result = await session.execute(select(Repo).where(Repo.full_name == repo_full_name))
    repo = result.scalar_one_or_none()
    if repo is None:
        repo = Repo(full_name=repo_full_name)
        session.add(repo)
        await session.flush()

    # Dedup: skip if we've already reviewed this exact commit on this PR
    existing = await session.execute(
        select(Review).where(
            Review.repo_id == repo.id,
            Review.pr_number == pr_number,
            Review.commit_sha == commit_sha,
        )
    )
    if existing.scalar_one_or_none() is not None:
        return {"status": "skipped", "reason": "commit already reviewed"}

    review = Review(repo_id=repo.id, pr_number=pr_number, commit_sha=commit_sha, status=ReviewStatus.pending)
    session.add(review)
    await session.commit()
    await session.refresh(review)

    background_tasks.add_task(process_review, review.id)
    logger.info("Queued review %s for %s#%s @ %s", review.id, repo_full_name, pr_number, commit_sha[:7])

    return {"status": "queued", "review_id": str(review.id)}
