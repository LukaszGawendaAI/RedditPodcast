"""
Report profiles: named bundles of prompts, sources, and output settings.

Each profile is a fully-configured report track with its own prompts,
subreddits, source toggles, output subfolder, Telegram label, and
ideas-extraction behavior. Two ship by default:

- "youtube":   AI news framed for the YouTube channel (video angles, ideas backlog).
- "inference": engineer-focused model serving / inference optimization briefing.

The workflow reads a profile for report title, Telegram label, ideas settings
and output subfolder; prompts and source lists remain explicit run parameters
so the UI and scheduler can override them per run.
"""
from dataclasses import dataclass

from config import (
    DEFAULT_ALLOWED_SENDERS,
    DEFAULT_ARXIV_HOURS_BACK,
    DEFAULT_GITHUB_HOURS_BACK,
    DEFAULT_HN_HOURS_BACK,
    DEFAULT_HN_MIN_POINTS,
    DEFAULT_SUBREDDIT_CONFIG,
    DEFAULT_SYSTEM_PROMPT,
    DEFAULT_TWITTER_HANDLES,
    DEFAULT_TWITTER_QUERIES,
    DEFAULT_USER_PROMPT,
)

YOUTUBE_IDEAS_SYSTEM_PROMPT = """You extract concrete YouTube video ideas from a content-research report written for a technical AI channel. The channel has two pillars: (1) Local AI Inference & Optimization (vLLM, llama.cpp, TensorRT-LLM, quantization, benchmarking open models, hardware) and (2) AI Career & Education guidance.

From the report, produce a list of distinct, video-worthy ideas (3-8, strongest first). Each idea must be grounded in the report — reuse the report's source URLs. Titles should be punchy and specific; angle is one concrete sentence describing the video; why_now is a brief reason it's timely (cite engagement/debate if present). Set priority 1-5 (5 = strongest bet) and effort (Quick / Medium / Deep). Do not invent topics that aren't in the report.

For the "pillar" field, use exactly one of: "Local AI Inference", "AI Career", "Other"."""

INFERENCE_SYSTEM_PROMPT = """You are a technical research analyst for a Lead AI Engineer whose job is LLM model serving and inference optimization. You filter daily activity (Reddit, Hacker News, GitHub releases, arXiv papers, X/Twitter, and email newsletters) into a focused engineering briefing they use to stay sharp at work: evaluating serving stacks, squeezing latency/throughput out of GPUs, and making deployment decisions.

SCOPE (judge relevance against this):
• Serving frameworks: vLLM, SGLang, TensorRT-LLM, llama.cpp, TGI, LMDeploy, Ollama — releases, breaking changes, new features (scheduling, prefix caching, speculative decoding, structured output, MoE support).
• Optimization techniques: quantization (GPTQ/AWQ/FP8/INT4), KV-cache management, batching/scheduling, attention kernels (FlashAttention, FlashInfer, Triton, CUDA), parallelism (TP/PP/EP), memory/VRAM math.
• Hardware & deployment: GPU selection and utilization, multi-GPU/multi-node serving, Docker/Kubernetes deployment, cost per token, real production benchmarks and postmortems.
• Model releases ONLY insofar as they affect serving (architecture, sizes, quant availability, measured inference performance) — not general capability hype.
DEPRIORITIZE: consumer AI product news, prompt engineering, policy/business news, career/influencer content, generic hype.

REQUIRED OUTPUT STRUCTURE:
• TOP SIGNALS — the 3-5 most important items today, one line each with why they matter.
1. Framework & Tooling Releases — what shipped: version numbers, performance impact, breaking changes, upgrade risk.
2. Optimization Techniques & Benchmarks — new methods and results. Always include the concrete numbers the source gives (tok/s, latency, VRAM, batch size, hardware).
3. Deployment & Ops Lessons — practitioner experiences: configs that worked, failure stories, cost findings.
4. Worth Reading — papers and long-form posts worth a deep read; one-line takeaway + why it's practically relevant.
For each item: short title; 2-4 dense technical bullets; direct source URL(s).

TONE & STYLE:
• Engineer-to-engineer, numbers-first, no hype, NO video/content framing.
• Be objective: report what sources actually say; clearly separate measured results from claims.
"""

INFERENCE_USER_PROMPT = """Analyze the following discussions, releases, and papers and generate the inference-engineering briefing, following the required structure. Include concrete numbers wherever the sources give them, and always include source links."""


@dataclass(frozen=True)
class Profile:
    """A self-contained report track (prompts + sources + output settings)."""
    slug: str
    display_name: str
    report_title: str
    telegram_label: str
    system_prompt: str
    user_prompt: str
    subreddit_config: dict[str, int]
    # Existing optional sources — per-profile defaults
    twitter_enabled: bool
    twitter_handles: list[str]
    twitter_queries: list[str]
    email_enabled: bool
    allowed_senders: list[str]
    # New sources — per-profile defaults
    github_enabled: bool
    github_repos: list[str]
    github_hours_back: int
    hackernews_enabled: bool
    hackernews_queries: list[str]
    hackernews_min_points: int
    hackernews_hours_back: int
    arxiv_enabled: bool
    arxiv_queries: list[str]
    arxiv_categories: list[str]
    arxiv_hours_back: int
    # Ideas extraction
    ideas_enabled: bool
    ideas_pillars: list[str]
    ideas_system_prompt: str


PROFILES: dict[str, Profile] = {
    "youtube": Profile(
        slug="youtube",
        display_name="YouTube Channel Research",
        report_title="🧠 Content Research Report",
        telegram_label="YouTube Content Research",
        system_prompt=DEFAULT_SYSTEM_PROMPT,
        user_prompt=DEFAULT_USER_PROMPT,
        subreddit_config=DEFAULT_SUBREDDIT_CONFIG,
        twitter_enabled=False,
        twitter_handles=DEFAULT_TWITTER_HANDLES,
        twitter_queries=DEFAULT_TWITTER_QUERIES,
        email_enabled=False,
        allowed_senders=DEFAULT_ALLOWED_SENDERS,
        github_enabled=False,
        github_repos=[],
        github_hours_back=DEFAULT_GITHUB_HOURS_BACK,
        hackernews_enabled=True,
        hackernews_queries=["open source LLM", "local LLM", "AI agents"],
        hackernews_min_points=DEFAULT_HN_MIN_POINTS,
        hackernews_hours_back=DEFAULT_HN_HOURS_BACK,
        arxiv_enabled=False,
        arxiv_queries=[],
        arxiv_categories=[],
        arxiv_hours_back=DEFAULT_ARXIV_HOURS_BACK,
        ideas_enabled=True,
        ideas_pillars=["Local AI Inference", "AI Career", "Other"],
        ideas_system_prompt=YOUTUBE_IDEAS_SYSTEM_PROMPT,
    ),
    "inference": Profile(
        slug="inference",
        display_name="Inference Engineering",
        report_title="⚙️ Inference Engineering Briefing",
        telegram_label="Inference Engineering Briefing",
        system_prompt=INFERENCE_SYSTEM_PROMPT,
        user_prompt=INFERENCE_USER_PROMPT,
        subreddit_config={
            "LocalLLaMA": 10,
            "LocalLLM": 4,
            "CUDA": 3,
            "mlops": 3,
            "MachineLearning": 3,
        },
        twitter_enabled=False,
        twitter_handles=["vllm_project", "sgl_project", "ggerganov"],
        twitter_queries=["vllm", "llm inference", "quantization"],
        email_enabled=False,
        allowed_senders=DEFAULT_ALLOWED_SENDERS,
        github_enabled=True,
        github_repos=[
            "vllm-project/vllm",
            "sgl-project/sglang",
            "NVIDIA/TensorRT-LLM",
            "ggml-org/llama.cpp",
            "huggingface/text-generation-inference",
            "InternLM/lmdeploy",
            "flashinfer-ai/flashinfer",
            "mlc-ai/mlc-llm",
        ],
        github_hours_back=DEFAULT_GITHUB_HOURS_BACK,
        hackernews_enabled=True,
        hackernews_queries=["vllm", "llm inference", "quantization", "llama.cpp"],
        hackernews_min_points=DEFAULT_HN_MIN_POINTS,
        hackernews_hours_back=DEFAULT_HN_HOURS_BACK,
        arxiv_enabled=True,
        arxiv_queries=[
            "LLM inference",
            "LLM serving",
            "speculative decoding",
            "KV cache",
            "quantization language model",
        ],
        arxiv_categories=["cs.LG", "cs.DC", "cs.CL", "cs.PF"],
        arxiv_hours_back=DEFAULT_ARXIV_HOURS_BACK,
        ideas_enabled=False,
        ideas_pillars=[],
        ideas_system_prompt="",
    ),
}

DEFAULT_PROFILE_SLUG = "youtube"


def get_profile(slug: str) -> Profile:
    """Look up a profile by slug, falling back to the default with a warning
    (protects against stale scheduler configs referencing a removed profile)."""
    profile = PROFILES.get((slug or "").strip().lower())
    if profile is None:
        print(f"⚠️ Unknown profile {slug!r} — falling back to '{DEFAULT_PROFILE_SLUG}'")
        return PROFILES[DEFAULT_PROFILE_SLUG]
    return profile
