"""
GitHub release fetching via the public REST API.

Polls recent releases from configured repos (inference/serving frameworks by
default). Works unauthenticated — 60 req/h per IP, plenty for a daily run over
~8 repos; set GITHUB_TOKEN in .env for 5000 req/h when iterating manually.

The source degrades gracefully: no repos configured -> ("", []); per-repo
errors become ❌ blocks in the formatted text; an exhausted rate limit stops
further repo calls instead of burning the budget. Never raises.

Merged-PR / changelog fetching is deliberately deferred (the GitHub Search API
allows only 10 req/min unauthenticated); add an `include_prs` flag here later
if release notes turn out to be too coarse.
"""
import asyncio
import os
from datetime import datetime, timedelta, timezone
from typing import List, Optional, Tuple

import httpx

from config import GITHUB_API_BASE_URL

_MAX_BODY_CHARS = 3000


class _RateLimited(Exception):
    """Raised when the GitHub rate limit is exhausted (stops the repo loop)."""


def _headers() -> dict:
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    token = os.getenv("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _parse_timestamp(value: str) -> Optional[datetime]:
    """Parse an ISO timestamp like '2026-07-15T19:35:32Z' into a tz-aware datetime."""
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _normalize_release(repo: str, r: dict) -> dict:
    body = (r.get("body") or "").strip()
    if len(body) > _MAX_BODY_CHARS:
        body = body[:_MAX_BODY_CHARS] + "\n…(truncated)"
    return {
        "repo": repo,
        "type": "release",
        "name": r.get("name") or r.get("tag_name") or "",
        "tag": r.get("tag_name") or "",
        "url": r.get("html_url") or f"https://github.com/{repo}/releases",
        "published_at": r.get("published_at") or "",
        "author": (r.get("author") or {}).get("login", ""),
        "prerelease": bool(r.get("prerelease")),
        "body": body,
    }


def _within_window(release: dict, cutoff: Optional[datetime]) -> bool:
    """Keep the release if it's newer than cutoff (or if its time can't be parsed)."""
    if cutoff is None:
        return True
    published = _parse_timestamp(release.get("published_at", ""))
    if published is None:
        return True
    return published >= cutoff


def _format_releases(repo: str, releases: List[dict]) -> str:
    """Format releases into a text block (ends each with a LINK: line)."""
    formatted = f"=== GITHUB RELEASES: {repo} ===\n\n"
    for i, rel in enumerate(releases, 1):
        title = rel["name"] or rel["tag"]
        formatted += f"{i}. {title}"
        if rel["tag"] and rel["tag"] != title:
            formatted += f" ({rel['tag']})"
        if rel["prerelease"]:
            formatted += " [pre-release]"
        formatted += "\n"
        if rel["published_at"]:
            formatted += f"   🕐 Published: {rel['published_at']}\n"
        if rel["body"]:
            formatted += "\n".join(f"   {line}" for line in rel["body"].splitlines())
            formatted += "\n"
        formatted += f"   LINK: {rel['url']}\n\n"
    return formatted.strip()


async def fetch_repo_releases(
    http_client: httpx.AsyncClient,
    repo: str,
    cutoff: Optional[datetime],
    max_releases: int = 3,
) -> Tuple[str, List[dict]]:
    """Fetch recent releases for one repo. Raises _RateLimited on an exhausted
    rate limit so the caller can stop; other errors become an error block."""
    repo = repo.strip().strip("/")
    print(f"\n🔍 Fetching releases for {repo}...")
    try:
        resp = await http_client.get(
            f"{GITHUB_API_BASE_URL}/repos/{repo}/releases",
            params={"per_page": 10},
            headers=_headers(),
        )
        if resp.status_code in (403, 429) and resp.headers.get("x-ratelimit-remaining") == "0":
            raise _RateLimited(repo)
        resp.raise_for_status()
        # Keep prereleases (RCs of vLLM/TRT-LLM are exactly the news wanted), skip drafts.
        releases = [_normalize_release(repo, r) for r in resp.json() if not r.get("draft")]
        releases = [r for r in releases if _within_window(r, cutoff)][:max_releases]
        print(f"✅ Found {len(releases)} recent release(s) for {repo}")
        if not releases:
            return "", []
        return _format_releases(repo, releases), releases
    except _RateLimited:
        raise
    except Exception as e:
        error_msg = f"❌ Error fetching releases for {repo}: {str(e)}"
        print(error_msg)
        return error_msg, []


async def fetch_all_github_data(
    http_client: httpx.AsyncClient,
    repos: Optional[List[str]] = None,
    hours_back: int = 48,
    max_releases_per_repo: int = 3,
) -> Tuple[str, List[dict]]:
    """
    Fetch recent releases from the configured repos ("owner/repo" strings).

    Returns (formatted_text, raw_release_dicts). Degrades gracefully to ("", [])
    when no repos are configured or nothing was published in the window.
    """
    repos = [r.strip() for r in (repos or []) if r and r.strip()]
    if not repos:
        print("ℹ️ No GitHub repos configured — skipping GitHub source")
        return "", []

    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours_back) if hours_back else None

    print(f"🐙 Fetching GitHub releases ({len(repos)} repos, last {hours_back}h)...")

    all_blocks: List[str] = []
    all_releases: List[dict] = []

    for i, repo in enumerate(repos):
        try:
            block, releases = await fetch_repo_releases(
                http_client, repo, cutoff, max_releases_per_repo
            )
        except _RateLimited:
            skipped = ", ".join(repos[i:])
            all_blocks.append(
                "❌ GitHub rate limit exhausted — set GITHUB_TOKEN in .env for "
                f"5000 req/h (skipped: {skipped})"
            )
            print("❌ GitHub rate limit exhausted — stopping remaining repo fetches")
            break
        if block:
            all_blocks.append(block)
        all_releases.extend(releases)

        # Light rate limiting between calls
        if i < len(repos) - 1:
            await asyncio.sleep(0.3)

    if not all_releases and not all_blocks:
        return "", []

    formatted = "GITHUB RELEASES RAW DATA\n" + "=" * 80 + "\n\n"
    formatted += "\n\n".join(all_blocks)

    print(f"\n✅ Fetched {len(all_releases)} release(s) total\n")
    return formatted, all_releases
