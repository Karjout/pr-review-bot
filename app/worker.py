import logging
from datetime import UTC, datetime

from sqlalchemy import select

from app.config import get_settings
from app.db import SessionLocal
from app.github_client import GitHubClient
from app.models import Finding, Repo, Review, ReviewStatus, Severity, Usage
from app.reviewer import Reviewer

logger = logging.getLogger(__name__)

# Rough $ per 1K tokens per provider, used only for the cost_estimate column. Update to match your model.
# Local providers are free; unlisted providers fall back to the "openai" rate as a rough estimate.
PRICE_PER_1K_TOKENS = {
    "openai": (0.00015, 0.0006),
    "anthropic": (0.003, 0.015),
    "groq": (0.0, 0.0),
    "ollama": (0.0, 0.0),
}


async def process_review(review_id) -> None:
    """Entry point invoked as a background task after a PR webhook is accepted.
    Loads the review + repo, fetches the diff, runs the LLM review, persists findings,
    and posts the result back to GitHub as an inline review + check run.
    """
    github = GitHubClient()
    reviewer = Reviewer()

    async with SessionLocal() as session:
        review = await session.get(Review, review_id)
        if review is None:
            logger.error("Review %s not found", review_id)
            return

        repo = await session.get(Repo, review.repo_id)
        owner, repo_name = repo.full_name.split("/", 1)

        review.status = ReviewStatus.running
        await session.commit()

        try:
            files = await github.get_pr_files(owner, repo_name, review.pr_number)

            if not files:
                await github.create_check_run(
                    owner, repo_name, review.commit_sha,
                    conclusion="neutral",
                    title="No reviewable changes",
                    summary="No files matched the review criteria (after filtering ignored paths).",
                )
                review.status = ReviewStatus.completed
                review.completed_at = datetime.now(UTC)
                await session.commit()
                return

            findings, summaries, tokens_in, tokens_out = await reviewer.review_files(files)

            for f in findings:
                session.add(
                    Finding(
                        review_id=review.id,
                        file_path=f.file,
                        line=f.line,
                        severity=Severity(f.severity),
                        category=f.category,
                        message=f.message,
                    )
                )

            price_in, price_out = PRICE_PER_1K_TOKENS.get(
                get_settings().llm_provider, PRICE_PER_1K_TOKENS["openai"]
            )
            cost = (tokens_in / 1000) * price_in + (tokens_out / 1000) * price_out
            session.add(Usage(review_id=review.id, tokens_in=tokens_in, tokens_out=tokens_out, cost_estimate=cost))

            has_blocking = any(f.severity in ("error", "security") for f in findings)

            comments = [
                {"path": f.file, "line": f.line, "body": f"**[{f.severity}/{f.category}]** {f.message}"}
                for f in findings
                if f.line is not None
            ]
            summary_body = _build_summary(findings, summaries)

            if comments:
                await github.create_review(
                    owner, repo_name, review.pr_number, review.commit_sha,
                    summary=summary_body,
                    comments=comments,
                    event="REQUEST_CHANGES" if has_blocking else "COMMENT",
                )
            await github.create_check_run(
                owner, repo_name, review.commit_sha,
                conclusion="failure" if has_blocking else "success",
                title=f"{len(findings)} finding(s)" if findings else "No issues found",
                summary=summary_body,
            )

            review.status = ReviewStatus.completed
            review.completed_at = datetime.now(UTC)
            await session.commit()

        except Exception as exc:  # noqa: BLE001 - we want to persist any failure reason
            logger.exception("Review %s failed", review_id)
            review.status = ReviewStatus.failed
            review.error = str(exc)[:500]
            await session.commit()


def _build_summary(findings, per_file_summaries) -> str:
    lines = [f"**AI PR Review** \u2014 {len(findings)} finding(s) across the diff.", ""]
    if per_file_summaries:
        lines.append("**Per-file summary:**")
        lines.extend(per_file_summaries)
        lines.append("")
    if not findings:
        lines.append("No issues found.")
    return "\n".join(lines)


async def get_or_create_repo(session, full_name: str) -> Repo:
    result = await session.execute(select(Repo).where(Repo.full_name == full_name))
    repo = result.scalar_one_or_none()
    if repo is None:
        repo = Repo(full_name=full_name)
        session.add(repo)
        await session.flush()
    return repo
