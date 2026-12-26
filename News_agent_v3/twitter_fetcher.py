"""
X / Twitter data fetching via a pluggable 3rd-party scraper API.

The legacy twitterapi.io default is retired. Set TWITTER_API_BASE_URL and
TWITTER_API_KEY together for a compatible provider. Response parsing lives
in `_normalize_tweet` and `_extract_tweets`.

The source degrades gracefully: if no API key is configured, or no handles /
queries are requested, `fetch_all_twitter_data` returns ("", []) and the
workflow simply skips Twitter (same pattern as the optional email source).
"""
import asyncio
import os
from datetime import datetime, timedelta, timezone
from typing import List, Optional, Tuple

import httpx


def _get_credentials() -> Tuple[Optional[str], str]:
    """Return (api_key, base_url) from the environment."""
    api_key = os.getenv("TWITTER_API_KEY")
    base_url = os.getenv("TWITTER_API_BASE_URL", "https://api.twitterapi.io").rstrip("/")
    return api_key, base_url


def _extract_tweets(payload: dict) -> List[dict]:
    """
    Pull the list of tweet objects out of a provider response.

    Handles the common shapes: {"tweets": [...]}, {"data": [...]},
    {"data": {"tweets": [...]}}. Isolated here so swapping providers is a
    one-place change.
    """
    if not isinstance(payload, dict):
        return []
    if isinstance(payload.get("tweets"), list):
        return payload["tweets"]
    data = payload.get("data")
    if isinstance(data, list):
        return data
    if isinstance(data, dict) and isinstance(data.get("tweets"), list):
        return data["tweets"]
    return []


def _normalize_tweet(t: dict) -> dict:
    """
    Map a provider-specific tweet object to a stable internal shape.

    Tolerant of field-name variations across providers (text/full_text,
    likeCount/favorite_count, author.userName/screen_name, ...).
    """
    author = t.get("author") or t.get("user") or {}
    handle = (
        author.get("userName")
        or author.get("screen_name")
        or author.get("username")
        or t.get("userName")
        or "unknown"
    )
    tweet_id = str(t.get("id") or t.get("id_str") or t.get("tweet_id") or "")
    url = t.get("url") or (f"https://x.com/{handle}/status/{tweet_id}" if tweet_id else "")
    return {
        "id": tweet_id,
        "handle": handle,
        "author_name": author.get("name") or author.get("displayName") or handle,
        "text": t.get("text") or t.get("full_text") or t.get("content") or "",
        "created_at": t.get("createdAt") or t.get("created_at") or "",
        "likes": t.get("likeCount") or t.get("favorite_count") or t.get("likes") or 0,
        "retweets": t.get("retweetCount") or t.get("retweet_count") or t.get("retweets") or 0,
        "replies": t.get("replyCount") or t.get("reply_count") or t.get("replies") or 0,
        "url": url,
    }


def _parse_created_at(value: str) -> Optional[datetime]:
    """Best-effort parse of a tweet timestamp into a tz-aware datetime."""
    if not value:
        return None
    # Common Twitter format: "Wed Oct 10 20:19:24 +0000 2018"
    for fmt in ("%a %b %d %H:%M:%S %z %Y", "%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%dT%H:%M:%SZ"):
        try:
            dt = datetime.strptime(value, fmt)
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except (ValueError, TypeError):
            continue
    return None


def _within_window(tweet: dict, cutoff: Optional[datetime]) -> bool:
    """Keep the tweet if it's newer than cutoff (or if its time can't be parsed)."""
    if cutoff is None:
        return True
    created = _parse_created_at(tweet.get("created_at", ""))
    if created is None:
        return True  # don't drop tweets we can't date
    return created >= cutoff


def _format_tweets(header: str, tweets: List[dict]) -> str:
    """Format normalized tweets into a text block (ends each with a LINK: line)."""
    formatted = f"=== {header} ===\n\n"
    for i, tw in enumerate(tweets, 1):
        text = tw["text"].replace("\n", " ").strip()
        formatted += f"{i}. @{tw['handle']} ({tw['author_name']})\n"
        formatted += f"   📝 {text}\n"
        formatted += (
            f"   ❤️ {tw['likes']} | 🔁 {tw['retweets']} | 💬 {tw['replies']}"
        )
        if tw["created_at"]:
            formatted += f" | 🕐 {tw['created_at']}"
        formatted += "\n"
        if tw["url"]:
            formatted += f"   LINK: {tw['url']}\n"
        formatted += "\n"
    return formatted.strip()


async def _request_tweets(
    http_client: httpx.AsyncClient,
    base_url: str,
    api_key: str,
    path: str,
    params: dict,
) -> List[dict]:
    """Make a single GET request and return normalized tweets (or [] on error)."""
    url = f"{base_url}{path}"
    resp = await http_client.get(url, params=params, headers={"X-API-Key": api_key})
    resp.raise_for_status()
    payload = resp.json()
    return [_normalize_tweet(t) for t in _extract_tweets(payload)]


async def fetch_user_tweets(
    http_client: httpx.AsyncClient,
    handle: str,
    api_key: str,
    base_url: str,
    max_tweets: int = 20,
    cutoff: Optional[datetime] = None,
) -> Tuple[str, List[dict]]:
    """Fetch recent tweets from a single user handle."""
    handle = handle.lstrip("@").strip()
    print(f"\n🔍 Fetching tweets from @{handle}...")
    try:
        tweets = await _request_tweets(
            http_client, base_url, api_key,
            path="/twitter/user/last_tweets",
            params={"userName": handle},
        )
        tweets = [t for t in tweets if _within_window(t, cutoff)][:max_tweets]
        print(f"✅ Found {len(tweets)} tweet(s) from @{handle}")
        if not tweets:
            return "", []
        return _format_tweets(f"TWEETS from @{handle}", tweets), tweets
    except Exception as e:
        error_msg = f"❌ Error fetching tweets from @{handle}: {str(e)}"
        print(error_msg)
        return error_msg, []


async def fetch_search_tweets(
    http_client: httpx.AsyncClient,
    query: str,
    api_key: str,
    base_url: str,
    max_tweets: int = 20,
    cutoff: Optional[datetime] = None,
) -> Tuple[str, List[dict]]:
    """Fetch recent tweets matching a search query."""
    query = query.strip()
    print(f"\n🔍 Searching tweets for: {query!r}...")
    try:
        tweets = await _request_tweets(
            http_client, base_url, api_key,
            path="/twitter/tweet/advanced_search",
            params={"query": query, "queryType": "Latest"},
        )
        tweets = [t for t in tweets if _within_window(t, cutoff)][:max_tweets]
        print(f"✅ Found {len(tweets)} tweet(s) for {query!r}")
        if not tweets:
            return "", []
        return _format_tweets(f"TWEETS matching '{query}'", tweets), tweets
    except Exception as e:
        error_msg = f"❌ Error searching tweets for {query!r}: {str(e)}"
        print(error_msg)
        return error_msg, []


async def fetch_all_twitter_data(
    http_client: httpx.AsyncClient,
    handles: Optional[List[str]] = None,
    queries: Optional[List[str]] = None,
    max_tweets: int = 20,
    hours_back: int = 24,
) -> Tuple[str, List[dict]]:
    """
    Fetch tweets from the configured handles and search queries.

    Returns (formatted_text, raw_tweet_dicts). Degrades gracefully to ("", [])
    when no API key is configured or nothing is requested.
    """
    api_key, base_url = _get_credentials()

    handles = [h.strip() for h in (handles or []) if h and h.strip()]
    queries = [q.strip() for q in (queries or []) if q and q.strip()]

    if not api_key:
        print("ℹ️ TWITTER_API_KEY not set — skipping Twitter/X source")
        return "", []
    if not handles and not queries:
        print("ℹ️ No Twitter handles or queries configured — skipping Twitter/X source")
        return "", []

    # The workflow treats every non-empty block as source material for the LLM.
    if base_url.lower() in ("https://api.twitterapi.io", "http://api.twitterapi.io"):
        print("TwitterAPI.io shut down. Skipping X until a compatible "
              "TWITTER_API_BASE_URL and matching TWITTER_API_KEY are configured.")
        return "", []

    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours_back) if hours_back else None

    print(f"🐦 Fetching Twitter/X data ({len(handles)} handles, {len(queries)} queries)...")

    all_blocks: List[str] = []
    all_tweets: List[dict] = []
    targets = (
        [("user", h) for h in handles] + [("search", q) for q in queries]
    )

    for i, (kind, value) in enumerate(targets):
        if kind == "user":
            block, tweets = await fetch_user_tweets(
                http_client, value, api_key, base_url, max_tweets, cutoff
            )
        else:
            block, tweets = await fetch_search_tweets(
                http_client, value, api_key, base_url, max_tweets, cutoff
            )
        if block:
            all_blocks.append(block)
        all_tweets.extend(tweets)

        # Light rate limiting between calls
        if i < len(targets) - 1:
            await asyncio.sleep(0.5)

    if not all_tweets and not all_blocks:
        return "", []

    formatted = "TWITTER/X RAW DATA - TWEETS\n" + "=" * 80 + "\n\n"
    formatted += "\n\n".join(all_blocks)

    print(f"\n✅ Fetched {len(all_tweets)} tweet(s) total\n")
    return formatted, all_tweets
