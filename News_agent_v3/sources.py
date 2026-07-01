"""
Lightweight multi-source abstraction.

Each fetcher (Reddit, Twitter/X, Email) produces a formatted text block. The
workflow wraps every fetcher's output in a `SourceResult` and combines the
enabled ones into a single payload for the AI analyzer.
"""
from dataclasses import dataclass
from typing import Any, Optional


@dataclass
class SourceResult:
    """Normalized result from a single data source."""
    name: str                    # "reddit" | "twitter" | "email"
    content: str = ""            # formatted text block for the LLM ("" if nothing)
    raw: Optional[Any] = None    # raw payload to persist (str / list[dict] / None)
    count: int = 0               # item count, used for summaries
    enabled: bool = True         # False if the source was skipped (disabled / no creds)


def combine_sources(results: list[SourceResult]) -> str:
    """Join the content of all enabled, non-empty sources into one payload."""
    blocks = [r.content for r in results if r.enabled and r.content and r.content.strip()]
    return "\n\n---\n\n".join(blocks)
