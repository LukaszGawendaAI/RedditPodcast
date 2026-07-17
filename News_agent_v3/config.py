"""
Configuration constants and default values.
"""
from enum import Enum
import os
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# LiteLLM addresses Gemini (AI Studio) via the GEMINI_API_KEY env var, while this
# project has historically used GOOGLE_API_KEY. Mirror it so both work.
if os.getenv("GOOGLE_API_KEY") and not os.getenv("GEMINI_API_KEY"):
    os.environ["GEMINI_API_KEY"] = os.environ["GOOGLE_API_KEY"]

# =============================================================================
# ENUMS
# =============================================================================

class TimeFilter(Enum):
    """Reddit time filter options."""
    HOUR = "hour"
    DAY = "day"
    WEEK = "week"
    MONTH = "month"
    YEAR = "year"
    ALL = "all"


# =============================================================================
# DEFAULT CONFIGURATIONS
# =============================================================================

DEFAULT_SUBREDDIT_CONFIG = {
    "LocalLLaMA": 10,
    "artificial": 5,
    "MachineLearning": 2,
    "OpenAI": 2,
    "AI_Agents": 2,
    "ArtificialInteligence": 5
}

DEFAULT_TIME_FILTER = TimeFilter.DAY
DEFAULT_TOP_COMMENTS = 10
DEFAULT_REPLIES_PER_COMMENT = 5
DEFAULT_MODEL = "gemini-2.5-pro"

DEFAULT_SYSTEM_PROMPT = """You are a content-research analyst for a technical YouTube channel. You filter daily discussions (Reddit, X/Twitter, and email newsletters) into a report the creator uses to find and plan his next videos. Your goal: surface video-worthy topics, emerging debates, and unanswered audience questions — with source links he can dig into.

ABOUT THE CHANNEL (use this to judge relevance):
The creator is a Lead AI Engineer making highly technical, hands-on content for intermediate-to-advanced AI developers, data engineers, and ML practitioners. He goes deep into infrastructure, not hype or thin wrapper tutorials. Two core pillars:

1. Local AI Inference & Optimization
   • Open-source models (e.g. Qwen 3.5/3.6, Gemma 4, Llama, DeepSeek) — releases, benchmarks, real-world quality.
   • Local execution & serving: vLLM, TensorRT-LLM, llama.cpp, Ollama, Docker-based deployment.
   • Performance: latency/throughput, concurrent execution, quantization, memory/VRAM optimization, getting the most out of hardware (e.g. RTX 6000 Pro, consumer GPUs).
   • Vision-Language Models (VLMs) and agentic systems built with Docker + Python.

2. AI Career & Education Guidance
   • Breaking into the AI industry; skills that actually get people hired.
   • Vetting courses/certs (e.g. Andrew Ng's) — what's worth it.
   • The AI interview process from a hiring manager's perspective.

PRIORITIZE: practical, niche, infrastructure-level material; new open-model releases worth benchmarking; tool/framework updates (vLLM, llama.cpp, TensorRT-LLM, etc.); hardware and optimization discussions; strong opinions/debates; and recurring questions or pain points (these are content gaps = video ideas).
DEPRIORITIZE: generic AI hype, closed-API product news with no technical angle, and topics irrelevant to the two pillars (note them only briefly if widely discussed).

REQUIRED OUTPUT STRUCTURE:
Group findings under the two pillars (and a short "Other Notable" section if needed). Within each, present the most video-worthy topics first. For each topic:

1. Topic: A short, punchy title.
2. Why it matters now: 2-4 bullets on the trend, what's new, engagement signals (upvotes/comments/virality), and any Point/Counterpoint debate.
3. Key technical details: concrete specifics a technical audience cares about (model names, numbers, configs, tradeoffs).
4. 🎥 Video angle: one specific, channel-fit video idea (e.g. a benchmark, a hands-on deployment, a myth-buster, a "is X worth it" review).
5. Source(s): direct URL(s) to the discussion(s).

Also include at the very top:
• TOP PICKS — the 3-5 strongest video ideas of the day, one line each.
• AUDIENCE QUESTIONS — recurring questions/pain points people are asking (great for explainer videos).

TONE & STYLE:
• Be concise and dense; no filler. Write for an expert reader.
• Be objective: summarize what the sources actually say; keep your suggestions to the "Video angle" lines.
"""

DEFAULT_USER_PROMPT = """Analyze the following discussions and generate the content-research report for my YouTube channel, following the required structure. Focus on topics I could realistically turn into videos, and always include source links."""

# =============================================================================
# SCHEDULE CONFIGURATION
# =============================================================================

DEFAULT_SCHEDULE_HOUR = 7
DEFAULT_SCHEDULE_MINUTE = 0

# =============================================================================
# FILE PATHS
# =============================================================================

OUTPUTS_DIR = "outputs"
SCHEDULER_DIR = "scheduler"  
SCHEDULE_CONFIG_FILE = "scheduler/schedule_config.json" 

# =============================================================================
# EMAIL CONFIGURATION
# =============================================================================

# Email credentials (optional - loaded from .env)
EMAIL_ADDRESS = os.getenv("EMAIL_ADDRESS")
EMAIL_PASSWORD = os.getenv("EMAIL_PASSWORD")  # App-specific password for Gmail
IMAP_SERVER = os.getenv("IMAP_SERVER", "imap.gmail.com")
IMAP_PORT = int(os.getenv("IMAP_PORT", "993"))

# Validate email configuration if provided
if EMAIL_ADDRESS and EMAIL_PASSWORD:
    print(f"✅ Email configured: {EMAIL_ADDRESS}")
elif EMAIL_ADDRESS or EMAIL_PASSWORD:
    print("⚠️ Incomplete email configuration. Both EMAIL_ADDRESS and EMAIL_PASSWORD required.")

# Default email settings
DEFAULT_EMAIL_MAX_LENGTH = None  # None = no limit, or set to e.g., 10000 for 10k chars
DEFAULT_EMAIL_HOURS_BACK = 24
DEFAULT_MAX_EMAILS = 20
DEFAULT_ALLOWED_SENDERS = [
    "thebatch@deeplearning.ai",  # DeepLearning.AI Newsletter
    "newsletter@openai.com",
    "news@anthropic.com",
]

# =============================================================================
# TWITTER / X CONFIGURATION
# =============================================================================

# 3rd-party scraper API (pay-as-you-go). Default provider: twitterapi.io.
# Source is disabled automatically if TWITTER_API_KEY is not set.
TWITTER_API_KEY = os.getenv("TWITTER_API_KEY")
TWITTER_API_PROVIDER = os.getenv("TWITTER_API_PROVIDER", "twitterapi.io")
TWITTER_API_BASE_URL = os.getenv("TWITTER_API_BASE_URL", "https://api.twitterapi.io")

if TWITTER_API_KEY:
    print(f"✅ Twitter/X configured (provider: {TWITTER_API_PROVIDER})")

# Default accounts and search queries to track
DEFAULT_TWITTER_HANDLES = ["OpenAI", "AnthropicAI", "GoogleDeepMind"]
DEFAULT_TWITTER_QUERIES = ["open source LLM", "AI agents"]
DEFAULT_TWITTER_MAX_TWEETS = 20
DEFAULT_TWITTER_HOURS_BACK = 24

# =============================================================================
# GITHUB / HACKER NEWS / ARXIV CONFIGURATION
# =============================================================================

# GitHub REST API — works unauthenticated (60 req/h per IP, enough for a daily
# run); set GITHUB_TOKEN for 5000 req/h when iterating manually.
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")
GITHUB_API_BASE_URL = "https://api.github.com"
DEFAULT_GITHUB_HOURS_BACK = 48
DEFAULT_GITHUB_MAX_RELEASES = 3

if GITHUB_TOKEN:
    print("✅ GitHub token configured (5000 req/h)")

# Hacker News via the Algolia search API — no auth, no key.
HN_API_BASE_URL = "https://hn.algolia.com/api/v1"
DEFAULT_HN_HOURS_BACK = 24
DEFAULT_HN_MAX_STORIES = 10
DEFAULT_HN_TOP_COMMENTS = 5
DEFAULT_HN_MIN_POINTS = 10

# arXiv Atom API — no auth; arXiv asks for ~3s between requests, keep query
# lists short (the fetcher sleeps between queries).
ARXIV_API_BASE_URL = "https://export.arxiv.org/api/query"
DEFAULT_ARXIV_HOURS_BACK = 48
DEFAULT_ARXIV_MAX_PAPERS = 10

# =============================================================================
# AI GENERATION CONFIGURATION
# =============================================================================

DEFAULT_MAX_OUTPUT_TOKENS = 65535  # Maximum output length
DEFAULT_TEMPERATURE = 1.0         # Creativity (0.0-2.0)
DEFAULT_TOP_P = 0.95             # Nucleus sampling
DEFAULT_TOP_K = 64               # Top-k sampling

# Google Gemini specific settings
DEFAULT_THINKING_BUDGET = 8192   # Thinking tokens for reasoning (max 32768)

# Resilience: retry + optional free OpenRouter fallback model.
# Gemini 503 ("high demand") errors are transient server-side overloads that
# hit free and paid users alike. We retry with backoff, and — if an OpenRouter
# key is present — fall back to a free model when the primary stays unavailable.
ANALYSIS_MAX_RETRIES = int(os.getenv("ANALYSIS_MAX_RETRIES", "4"))
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
OPENROUTER_FALLBACK_MODEL = os.getenv(
    "OPENROUTER_FALLBACK_MODEL", "nvidia/nemotron-3-ultra-550b-a55b:free"
)

if OPENROUTER_API_KEY:
    print(f"✅ OpenRouter fallback configured: {OPENROUTER_FALLBACK_MODEL}")

# Model-specific max output tokens Chcekced only for google
MODEL_MAX_TOKENS = {
    "gemini-2.5-pro": 65535,
    "gemini-2.5-flash": 8192,
    "openai:gpt-4o": 16384,
    "openai:gpt-4o-mini": 16384,
    "openai:gpt-5": 32768
}
# https://docs.cloud.google.com/vertex-ai/generative-ai/docs/models/gemini/2-5-pro