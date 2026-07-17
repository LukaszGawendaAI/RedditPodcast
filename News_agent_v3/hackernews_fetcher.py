"""
Hacker News fetching via the Algolia search API (no auth, no key).

Searches recent stories per configured query, keeps the highest-scoring ones,
and pulls a few top-level comments per story. Stories are deduped across
queries by id. Note: the Algolia items API does not expose per-comment scores,
so "top comments" means the first N top-level comments in display order —
acceptable signal for a daily briefing.

The source degrades gracefully: no queries configured -> ("", []); per-query
exceptions become ❌ blocks in the formatted text. Never raises.
"""
import asyncio
import html
import re
from datetime import datetime, timedelta, timezone
from typing import List, Optional, Set, Tuple

import httpx

from config import HN_API_BASE_URL

_MAX_COMMENT_CHARS = 700


def _clean_html(text: str) -> str:
    """Strip HTML tags and entities from Algolia comment text."""
    if not text:
        return ""
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    return re.sub(r"\s+", " ", text).strip()


async def _fetch_story_comments(
    http_client: httpx.AsyncClient, story_id: str, top_comments: int
) -> List[dict]:
    """Fetch the first N non-empty top-level comments of a story ([] on error)."""
    try:
        resp = await http_client.get(f"{HN_API_BASE_URL}/items/{story_id}")
        resp.raise_for_status()
        comments = []
        for child in resp.json().get("children") or []:
            text = _clean_html(child.get("text") or "")
            if not text:
                continue
            if len(text) > _MAX_COMMENT_CHARS:
                text = text[:_MAX_COMMENT_CHARS] + " …(truncated)"
            comments.append({"author": child.get("author") or "", "text": text})
            if len(comments) >= top_comments:
                break
        return comments
    except Exception as e:
        print(f"⚠️ Could not fetch comments for HN story {story_id}: {e}")
        return []


def _format_stories(query: str, stories: List[dict]) -> str:
    """Format stories into a text block (ends each with a LINK: line)."""
    formatted = f"=== HACKER NEWS: '{query}' ===\n\n"
    for i, s in enumerate(stories, 1):
        formatted += f"{i}. {s['title']}\n"
        formatted += f"   ⬆️ {s['points']} points | 💬 {s['num_comments']} comments"
        if s["created_at"]:
            formatted += f" | 🕐 {s['created_at']}"
        formatted += "\n"
        if s["url"]:
            formatted += f"   🔗 Article: {s['url']}\n"
        for c in s["comments"]:
            formatted += f"   💬 {c['author']}: {c['text']}\n"
        formatted += f"   LINK: {s['hn_url']}\n\n"
    return formatted.strip()


async def fetch_query_stories(
    http_client: httpx.AsyncClient,
    query: str,
    cutoff_epoch: int,
    max_stories: int,
    min_points: int,
    top_comments: int,
    seen_ids: Set[str],
) -> Tuple[str, List[dict]]:
    """Fetch recent stories matching one query (skipping ids already seen)."""
    query = query.strip()
    print(f"\n🔍 Searching Hacker News for {query!r}...")
    try:
        resp = await http_client.get(
            f"{HN_API_BASE_URL}/search_by_date",
            params={
                "query": query,
                "tags": "story",
                "numericFilters": f"created_at_i>={cutoff_epoch},points>={min_points}",
                "hitsPerPage": max_stories * 2,
            },
        )
        resp.raise_for_status()
        hits = [h for h in resp.json().get("hits", []) if str(h.get("objectID")) not in seen_ids]
        hits.sort(key=lambda h: h.get("points") or 0, reverse=True)
        hits = hits[:max_stories]

        stories = []
        for hit in hits:
            story_id = str(hit.get("objectID") or "")
            seen_ids.add(story_id)
            story = {
                "id": story_id,
                "query": query,
                "title": hit.get("title") or "",
                "url": hit.get("url") or "",
                "hn_url": f"https://news.ycombinator.com/item?id={story_id}",
                "points": hit.get("points") or 0,
                "num_comments": hit.get("num_comments") or 0,
                "created_at": hit.get("created_at") or "",
                "author": hit.get("author") or "",
                "comments": [],
            }
            if story["num_comments"] and top_comments > 0:
                await asyncio.sleep(0.3)
                story["comments"] = await _fetch_story_comments(
                    http_client, story_id, top_comments
                )
            stories.append(story)

        print(f"✅ Found {len(stories)} HN story(ies) for {query!r}")
        if not stories:
            return "", []
        return _format_stories(query, stories), stories
    except Exception as e:
        error_msg = f"❌ Error searching Hacker News for {query!r}: {str(e)}"
        print(error_msg)
        return error_msg, []


async def fetch_all_hackernews_data(
    http_client: httpx.AsyncClient,
    queries: Optional[List[str]] = None,
    hours_back: int = 24,
    max_stories_per_query: int = 10,
    min_points: int = 10,
    top_comments: int = 5,
) -> Tuple[str, List[dict]]:
    """
    Fetch recent HN stories (+ top comments) for the configured queries.

    Returns (formatted_text, raw_story_dicts). Degrades gracefully to ("", [])
    when no queries are configured or nothing matches.
    """
    queries = [q.strip() for q in (queries or []) if q and q.strip()]
    if not queries:
        print("ℹ️ No Hacker News queries configured — skipping HN source")
        return "", []

    cutoff_epoch = int((datetime.now(timezone.utc) - timedelta(hours=hours_back)).timestamp())

    print(f"🗞 Fetching Hacker News data ({len(queries)} queries, last {hours_back}h)...")

    all_blocks: List[str] = []
    all_stories: List[dict] = []
    seen_ids: Set[str] = set()

    for i, query in enumerate(queries):
        block, stories = await fetch_query_stories(
            http_client, query, cutoff_epoch,
            max_stories_per_query, min_points, top_comments, seen_ids,
        )
        if block:
            all_blocks.append(block)
        all_stories.extend(stories)

        # Light rate limiting between queries
        if i < len(queries) - 1:
            await asyncio.sleep(0.3)

    if not all_stories and not all_blocks:
        return "", []

    formatted = "HACKER NEWS RAW DATA - STORIES & COMMENTS\n" + "=" * 80 + "\n\n"
    formatted += "\n\n".join(all_blocks)

    print(f"\n✅ Fetched {len(all_stories)} HN story(ies) total\n")
    return formatted, all_stories
