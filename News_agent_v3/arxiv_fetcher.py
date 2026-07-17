"""
arXiv paper fetching via the public Atom API (export.arxiv.org, no auth).

Searches recent submissions per configured phrase query, optionally restricted
to categories (e.g. cs.LG, cs.DC). Parsed with stdlib ElementTree — no new
dependency. Papers are deduped across queries by base arXiv id.

arXiv asks for ~3 seconds between API requests, so keep query lists short
(≤5 per profile) — the fetcher sleeps 3s between queries.

The source degrades gracefully: no queries configured -> ("", []); per-query
exceptions become ❌ blocks in the formatted text. Never raises.
"""
import asyncio
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from typing import List, Optional, Set, Tuple

import httpx

from config import ARXIV_API_BASE_URL

_ATOM_NS = {"atom": "http://www.w3.org/2005/Atom"}
_MAX_SUMMARY_CHARS = 1500


def _parse_timestamp(value: str) -> Optional[datetime]:
    """Parse an ISO timestamp like '2026-07-15T18:59:59Z' into a tz-aware datetime."""
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _parse_entry(entry: ET.Element, query: str) -> dict:
    def _text(tag: str) -> str:
        el = entry.find(f"atom:{tag}", _ATOM_NS)
        return (el.text or "").strip() if el is not None and el.text else ""

    arxiv_id = _text("id").rsplit("/", 1)[-1]  # e.g. "2607.12345v1"
    summary = " ".join(_text("summary").split())
    if len(summary) > _MAX_SUMMARY_CHARS:
        summary = summary[:_MAX_SUMMARY_CHARS] + " …(truncated)"
    authors = [
        (a.find("atom:name", _ATOM_NS).text or "").strip()
        for a in entry.findall("atom:author", _ATOM_NS)
        if a.find("atom:name", _ATOM_NS) is not None
    ]
    categories = [c.get("term", "") for c in entry.findall("atom:category", _ATOM_NS)]
    return {
        "id": arxiv_id,
        "query": query,
        "title": " ".join(_text("title").split()),
        "authors": authors,
        "summary": summary,
        "published": _text("published"),
        "link": f"https://arxiv.org/abs/{arxiv_id}",
        "categories": categories,
    }


def _format_papers(query: str, papers: List[dict]) -> str:
    """Format papers into a text block (ends each with a LINK: line)."""
    formatted = f"=== ARXIV: '{query}' ===\n\n"
    for i, p in enumerate(papers, 1):
        formatted += f"{i}. {p['title']}\n"
        if p["authors"]:
            authors = ", ".join(p["authors"][:3])
            if len(p["authors"]) > 3:
                authors += " et al."
            formatted += f"   👤 {authors}\n"
        formatted += f"   🕐 Published: {p['published']}"
        if p["categories"]:
            formatted += f" | 🏷 {', '.join(p['categories'][:4])}"
        formatted += "\n"
        formatted += f"   📝 {p['summary']}\n"
        formatted += f"   LINK: {p['link']}\n\n"
    return formatted.strip()


async def fetch_query_papers(
    http_client: httpx.AsyncClient,
    query: str,
    categories: List[str],
    cutoff: Optional[datetime],
    max_papers: int,
    seen_ids: Set[str],
) -> Tuple[str, List[dict]]:
    """Fetch recent papers matching one phrase query (skipping ids already seen)."""
    query = query.strip()
    print(f"\n🔍 Searching arXiv for {query!r}...")
    try:
        search_query = f'all:"{query}"'
        if categories:
            cat_expr = " OR ".join(f"cat:{c}" for c in categories)
            search_query += f" AND ({cat_expr})"

        resp = await http_client.get(
            ARXIV_API_BASE_URL,
            params={
                "search_query": search_query,
                "sortBy": "submittedDate",
                "sortOrder": "descending",
                "max_results": max_papers * 2,
            },
        )
        resp.raise_for_status()
        root = ET.fromstring(resp.text)

        papers = []
        for entry in root.findall("atom:entry", _ATOM_NS):
            paper = _parse_entry(entry, query)
            base_id = paper["id"].split("v")[0]  # dedupe ignores the version suffix
            if not base_id or base_id in seen_ids:
                continue
            published = _parse_timestamp(paper["published"])
            if cutoff and published and published < cutoff:
                continue
            seen_ids.add(base_id)
            papers.append(paper)
            if len(papers) >= max_papers:
                break

        print(f"✅ Found {len(papers)} arXiv paper(s) for {query!r}")
        if not papers:
            return "", []
        return _format_papers(query, papers), papers
    except Exception as e:
        error_msg = f"❌ Error searching arXiv for {query!r}: {str(e)}"
        print(error_msg)
        return error_msg, []


async def fetch_all_arxiv_data(
    http_client: httpx.AsyncClient,
    queries: Optional[List[str]] = None,
    categories: Optional[List[str]] = None,
    hours_back: int = 48,
    max_papers_per_query: int = 10,
) -> Tuple[str, List[dict]]:
    """
    Fetch recent arXiv papers for the configured phrase queries.

    Returns (formatted_text, raw_paper_dicts). Degrades gracefully to ("", [])
    when no queries are configured or nothing matches.
    """
    queries = [q.strip() for q in (queries or []) if q and q.strip()]
    categories = [c.strip() for c in (categories or []) if c and c.strip()]
    if not queries:
        print("ℹ️ No arXiv queries configured — skipping arXiv source")
        return "", []

    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours_back) if hours_back else None

    print(f"📄 Fetching arXiv data ({len(queries)} queries, last {hours_back}h)...")

    all_blocks: List[str] = []
    all_papers: List[dict] = []
    seen_ids: Set[str] = set()

    for i, query in enumerate(queries):
        block, papers = await fetch_query_papers(
            http_client, query, categories, cutoff, max_papers_per_query, seen_ids
        )
        if block:
            all_blocks.append(block)
        all_papers.extend(papers)

        # arXiv API courtesy: ~3s between requests
        if i < len(queries) - 1:
            await asyncio.sleep(3)

    if not all_papers and not all_blocks:
        return "", []

    formatted = "ARXIV RAW DATA - RECENT PAPERS\n" + "=" * 80 + "\n\n"
    formatted += "\n\n".join(all_blocks)

    print(f"\n✅ Fetched {len(all_papers)} arXiv paper(s) total\n")
    return formatted, all_papers
