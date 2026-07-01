"""
Video-idea extraction and the weekly ideas backlog.

After a report is generated, a cheap second LLM pass extracts a structured list
of YouTube video ideas from it. Each run appends its ideas (as a dated section)
to a single weekly Markdown file — the one file the creator reviews and pastes
into an AI to plan content.
"""
from datetime import datetime
from pathlib import Path
from typing import List, Literal, Optional

from pydantic import BaseModel, Field
from pydantic_ai import Agent

from ai_analyzer import build_run_model, run_agent_with_retry

WEEKLY_IDEAS_FILENAME = "ideas.md"

_EXTRACTION_SYSTEM_PROMPT = """You extract concrete YouTube video ideas from a content-research report written for a technical AI channel. The channel has two pillars: (1) Local AI Inference & Optimization (vLLM, llama.cpp, TensorRT-LLM, quantization, benchmarking open models, hardware) and (2) AI Career & Education guidance.

From the report, produce a list of distinct, video-worthy ideas (3-8, strongest first). Each idea must be grounded in the report — reuse the report's source URLs. Titles should be punchy and specific; angle is one concrete sentence describing the video; why_now is a brief reason it's timely (cite engagement/debate if present). Set priority 1-5 (5 = strongest bet) and effort (Quick / Medium / Deep). Do not invent topics that aren't in the report."""


class VideoIdea(BaseModel):
    """A single YouTube video idea extracted from a report."""
    title: str = Field(description="Punchy, specific video title")
    pillar: Literal["Local AI Inference", "AI Career", "Other"] = Field(
        description="Which channel pillar this fits"
    )
    angle: str = Field(description="One concrete sentence describing the video")
    why_now: str = Field(description="Brief reason it's timely / worth covering now")
    sources: List[str] = Field(default_factory=list, description="Source URLs from the report")
    effort: Literal["Quick", "Medium", "Deep"] = Field(description="Rough production effort")
    priority: int = Field(ge=1, le=5, description="1-5, where 5 is the strongest bet")


async def extract_video_ideas(
    report_text: str,
    model: str,
    *,
    max_output_tokens: int = 8192,
    temperature: float = 0.7,
    top_p: float = 0.95,
    top_k: int = 64,
    thinking_budget: int = 4096,
) -> List[VideoIdea]:
    """
    Extract structured video ideas from a report. Best-effort: returns [] on any
    failure so it never blocks report generation.
    """
    try:
        run_model = build_run_model(
            model,
            max_output_tokens=max_output_tokens,
            temperature=temperature,
            top_p=top_p,
            top_k=top_k,
            thinking_budget=thinking_budget,
        )
        agent = Agent(
            run_model,
            output_type=List[VideoIdea],
            system_prompt=_EXTRACTION_SYSTEM_PROMPT,
        )
        print("💡 Extracting video ideas from report...")
        result = await run_agent_with_retry(agent, report_text)
        ideas = result.output or []
        print(f"✅ Extracted {len(ideas)} video idea(s)")
        return ideas
    except Exception as e:
        print(f"⚠️ Video-idea extraction failed (skipping): {e}")
        return []


def render_ideas_md(ideas: List[VideoIdea], run_name: str, when: Optional[datetime] = None) -> str:
    """Render a dated Markdown section (checklist) for a run's ideas."""
    when = when or datetime.now()
    lines = [f"## {when.strftime('%Y-%m-%d %H:%M')} — {run_name}", ""]
    if not ideas:
        lines.append("_No ideas extracted for this run._")
        lines.append("")
        return "\n".join(lines)

    # Strongest ideas first
    for idea in sorted(ideas, key=lambda i: i.priority, reverse=True):
        lines.append(
            f"- [ ] **{idea.title}** · _{idea.pillar}_ · effort: {idea.effort} · priority: {idea.priority}/5"
        )
        lines.append(f"  - **Angle:** {idea.angle}")
        lines.append(f"  - **Why now:** {idea.why_now}")
        if idea.sources:
            lines.append(f"  - **Sources:** {', '.join(idea.sources)}")
    lines.append("")
    return "\n".join(lines)


def append_weekly_ideas(run_folder: Path, ideas: List[VideoIdea], run_name: str, when: Optional[datetime] = None) -> str:
    """
    Append this run's ideas to the weekly ideas.md (one level up from the run
    folder, i.e. the week-<n> folder). Creates the file with a header if needed.

    Returns the path to the weekly ideas file.
    """
    run_folder = Path(run_folder)
    week_folder = run_folder.parent           # outputs/<YYYY-MM>/week-<n>
    weekly_file = week_folder / WEEKLY_IDEAS_FILENAME

    if not weekly_file.exists():
        month = week_folder.parent.name        # <YYYY-MM>
        week = week_folder.name                 # week-<n>
        header = f"# 🎥 Video Ideas — {month} {week}\n\n"
        weekly_file.write_text(header, encoding="utf-8")

    with open(weekly_file, "a", encoding="utf-8") as f:
        f.write(render_ideas_md(ideas, run_name, when))
        f.write("\n")

    print(f"💾 Ideas appended to: {weekly_file}")
    return str(weekly_file)
