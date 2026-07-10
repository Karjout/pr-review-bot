import fnmatch

import httpx

from app.config import get_settings

GITHUB_API = "https://api.github.com"


class GitHubFile(dict):
    """Thin wrapper so callers can do file.filename / file.patch via .get()."""


class GitHubClient:
    def __init__(self) -> None:
        settings = get_settings()
        self._settings = settings
        self._headers = {
            "Authorization": f"Bearer {settings.github_token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    async def get_pr_files(self, owner: str, repo: str, pr_number: int) -> list[dict]:
        """Fetch the changed files for a PR, filtering out ignored paths and files with no patch
        (e.g. binary files, renames with no content change)."""
        files: list[dict] = []
        url = f"{GITHUB_API}/repos/{owner}/{repo}/pulls/{pr_number}/files"
        params = {"per_page": 100}

        async with httpx.AsyncClient(headers=self._headers, timeout=30) as client:
            while url:
                resp = await client.get(url, params=params)
                resp.raise_for_status()
                files.extend(resp.json())
                url = resp.links.get("next", {}).get("url")
                params = None  # only needed on first request; "next" url already has them

        filtered = [f for f in files if f.get("patch") and not self._is_ignored(f["filename"])]
        return filtered[: self._settings.max_files_per_review]

    def _is_ignored(self, path: str) -> bool:
        return any(fnmatch.fnmatch(path, pattern) for pattern in self._settings.ignored_path_patterns)

    async def create_review(
        self,
        owner: str,
        repo: str,
        pr_number: int,
        commit_sha: str,
        summary: str,
        comments: list[dict],
        event: str = "COMMENT",
    ) -> dict:
        """Post a PR review with inline comments plus a summary body.
        event: COMMENT | REQUEST_CHANGES | APPROVE
        comments: [{"path": "...", "line": int, "body": "..."}]
        """
        url = f"{GITHUB_API}/repos/{owner}/{repo}/pulls/{pr_number}/reviews"
        payload = {
            "commit_id": commit_sha,
            "body": summary,
            "event": event,
            "comments": comments,
        }
        async with httpx.AsyncClient(headers=self._headers, timeout=30) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            return resp.json()

    async def create_check_run(
        self,
        owner: str,
        repo: str,
        commit_sha: str,
        conclusion: str,  # success | failure | neutral
        title: str,
        summary: str,
    ) -> dict:
        url = f"{GITHUB_API}/repos/{owner}/{repo}/check-runs"
        payload = {
            "name": "AI PR Review",
            "head_sha": commit_sha,
            "status": "completed",
            "conclusion": conclusion,
            "output": {"title": title, "summary": summary},
        }
        async with httpx.AsyncClient(headers=self._headers, timeout=30) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            return resp.json()
