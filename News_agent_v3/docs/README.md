# News Agent 🤖

A daily **AI content-research tool**. It pulls discussions from **Reddit, X/Twitter, and email newsletters**, uses an LLM to turn them into a focused Markdown **report**, and extracts a running list of **video ideas** for a technical YouTube channel. Runs as a Gradio web app with manual + scheduled runs, on-demand podcast generation, and Telegram delivery.

> Originally a Reddit analyzer; now a multi-source research pipeline tuned for finding YouTube content.

## 📋 Features

- **Multi-source**: Reddit (posts + comments), X/Twitter (handles + search), and Gmail newsletters — combined into one analysis.
- **Content-research reports**: Markdown reports grouped by channel pillar, with a 🎥 *video angle* and source links per topic.
- **Weekly video-ideas backlog**: each run appends structured ideas to one `ideas.md` per week — the file you paste into an AI to plan content.
- **LiteLLM model routing**: one unified interface for Gemini, OpenAI, and OpenRouter models, with an automatic OpenRouter fallback on outages and retry-with-backoff.
- **Decoupled podcast**: generate audio narration from *any* past report, on demand (Gemini TTS).
- **Manual & scheduled**: run now, or schedule a daily run (always sent to Telegram).
- **Telegram integration**, **persistent scheduling**, **Docker deployment**, and **LLM-input transparency** (exact payload saved per run).

## 🚀 What It Does

### Report pipeline (manual or scheduled)
1. **📝 Configure** sources + AI settings in the UI.
2. **📡 Fetch** Reddit, and optionally X/Twitter and email newsletters.
3. **🧠 Analyze** the combined data into a Markdown report (content-research focused).
4. **💡 Extract ideas** — a second pass pulls structured video ideas and appends them to the week's `ideas.md`.
5. **💾 Save** everything into a date-organized run folder.
6. **📱 Notify** via Telegram (optional for manual; always for scheduled).

### Podcast (separate, on demand)
Pick any past report in the **Podcast** tab and synthesize an `audio.wav` narration of it. Reports never auto-generate audio.

### Purpose
Built to feed a technical YouTube channel — two pillars: **Local AI Inference & Optimization** (vLLM, llama.cpp, TensorRT-LLM, quantization, benchmarking open models, hardware) and **AI Career & Education**. Review a week of reports / the weekly ideas file to pick what to film.

## 🛠️ Installation

### Prerequisites
- **Docker & Docker Compose** (recommended) — or Python 3.12 + [uv](https://docs.astral.sh/uv/)
- **Reddit API credentials** (required)
- **Telegram Bot Token & Chat ID** (required)
- **An AI API key** — Google Gemini (recommended, free tier) and/or OpenAI
- **Optional**: OpenRouter key (fallback / extra models), Twitter scraper key, Gmail app password

### Setup
```bash
git clone https://github.com/LukaszGawendaAI/RedditPodcast.git
cd RedditPodcast/News_agent_v3
cp .env.example .env   # then fill in your keys
```

## 🔑 API Keys & Environment

Create a `.env` in the project root (see `.env.example`):

```env
# Reddit API (REQUIRED) — https://www.reddit.com/prefs/apps  (type: script)
REDDIT_CLIENT_ID=your_reddit_client_id
REDDIT_CLIENT_SECRET=your_reddit_client_secret

# Telegram (REQUIRED) — @BotFather for token, @userinfobot for chat id
TELEGRAM_BOT_TOKEN=123456789:ABCdef...
TELEGRAM_CHAT_ID=123456789

# AI model key (REQUIRED — at least one)
GOOGLE_API_KEY=your_google_gemini_key     # mirrored to GEMINI_API_KEY for LiteLLM
OPENAI_API_KEY=your_openai_key            # optional

# OpenRouter (OPTIONAL — enables fallback + openrouter:* / extra models)
OPENROUTER_API_KEY=your_openrouter_key
OPENROUTER_FALLBACK_MODEL=nvidia/nemotron-3-ultra-550b-a55b:free
ANALYSIS_MAX_RETRIES=4

# X / Twitter (OPTIONAL — set both values for a compatible provider)
# TWITTER_API_BASE_URL=https://your-provider.example
# TWITTER_API_KEY=your_new_provider_key
# TWITTER_API_PROVIDER=your_provider_name  # display label only

# Email newsletters (OPTIONAL — Gmail App Password, NOT your real password)
EMAIL_ADDRESS=your.email@gmail.com
EMAIL_PASSWORD=your_16_char_app_password
IMAP_SERVER=imap.gmail.com
IMAP_PORT=993

# Logfire (OPTIONAL — tracing/debugging)
LOGFIRE_TOKEN=your_logfire_token
```

> **Note on OpenRouter free models:** free endpoints require enabling the data policy at https://openrouter.ai/settings/privacy, otherwise they return an error envelope. Smaller free models are more reliable as a fallback than the large ones.

## 🧠 Models (LiteLLM)

All model calls route through **LiteLLM**, so adding/switching models is uniform and keys are resolved from the environment per provider. The **AI Model** dropdown includes:

| Dropdown value | Routed as | Needs |
|---|---|---|
| `gemini-2.5-pro`, `gemini-2.5-flash` | `gemini/...` | `GOOGLE_API_KEY` |
| `openai:gpt-4o` / `gpt-4o-mini` / `gpt-5` | `openai/...` | `OPENAI_API_KEY` |
| `openrouter:<model>` | `openrouter/...` | `OPENROUTER_API_KEY` |

- **Automatic fallback**: when the primary model isn't already OpenRouter and `OPENROUTER_API_KEY` is set, a sustained outage (e.g. Gemini 503) routes to `OPENROUTER_FALLBACK_MODEL`. Transient errors retry with exponential backoff (`ANALYSIS_MAX_RETRIES`).
- **Gemini-only knobs** (top-k, thinking budget) are passed through LiteLLM and silently dropped for providers that don't support them (`litellm.drop_params`).
- **Power users**: a `litellm:<provider/model>` value is passed straight to LiteLLM (set that provider's key in `.env`).

## ⚙️ Configuration

Defaults live in `config.py` and can be overridden per run in the UI.

**Subreddit format** (`SubredditName:PostLimit`, comma-separated):
```
LocalLLaMA:10, artificial:5, MachineLearning:2
```

**Time filter**: `hour | day | week | month | year | all`.

**Twitter**: comma-separated handles (no `@`) and/or search queries, with max tweets and hours-back.

**Email**: comma-separated allowed senders, hours-back, max emails. Requires Gmail IMAP enabled + an App Password.

The default **system/user prompts** are tuned to produce a content-research report (TOP PICKS, AUDIENCE QUESTIONS, per-topic 🎥 video angles) — edit them in the UI or in `config.py`.

## 📁 Output Layout

Runs are organized by month and week-of-month; ideas accumulate into one file per week:

```
outputs/
└── 2026-06/                         # month
    └── week-4/                      # week-of-month (1-5)
        ├── ideas.md                 # 🎥 weekly video-ideas backlog (appended each run)
        └── run_2026-06-25_13-43-46/
            ├── report.md            # the Markdown content-research report
            ├── raw_data.txt         # raw Reddit posts/comments
            ├── llm_input.txt        # exact payload sent to the LLM
            ├── twitter.json         # raw tweets (if Twitter enabled)
            ├── emails.json          # raw emails (if email enabled)
            └── audio.wav            # only if a podcast was generated for this run
```

> Legacy flat `outputs/run_*/analysis.txt` runs remain readable in the Reports and Podcast tabs.

## 🎯 Usage

```bash
# From project root — build & start
docker compose -f docker/docker-compose.yml up -d --build
docker compose -f docker/docker-compose.yml logs -f   # logs
docker compose -f docker/docker-compose.yml down       # stop
```
Then open **http://localhost:7860**. (Without Docker: `uv sync` then `uv run app.py`.)

The UI has four tabs:

- **📰 Run / Sources** — configure Reddit + optional X/Twitter + optional email, AI model/prompts/advanced settings, then **▶️ Run Report Now**. View/download the report and source files.
- **⏰ Schedule** — set a daily time + timezone and **✅ Enable Schedule**. Scheduled runs use the Run/Sources settings, always send to Telegram, and do **not** generate audio. *(Re-enable after changing prompts/sources to bake them into the saved schedule.)*
- **🎙️ Podcast** — pick a past report, choose TTS model/voice/tone, and generate an `audio.wav` (optionally sent to Telegram). Voices: Sadaltager, Aoede, Charon, Fenrir, Kore, Puck.
- **📚 Reports** — browse past reports and download their files; pick a **week** to view/download its `ideas.md`.

## 🏗️ Project Structure

```
News_agent_v3/
├── app.py               # Gradio UI (Run / Schedule / Podcast / Reports tabs)
├── workflow.py          # Orchestration: fetch sources → analyze → save → ideas → Telegram
├── scheduler.py         # Custom thread-based daily scheduler (JSON persistence)
├── sources.py           # SourceResult + combine_sources (multi-source merge)
├── reddit_fetcher.py    # Reddit via AsyncPRAW
├── twitter_fetcher.py   # X/Twitter via 3rd-party scraper API (httpx, provider-agnostic)
├── email_fetcher.py     # Gmail IMAP newsletter fetcher
├── ai_analyzer.py       # LiteLLM model routing, fallback + retry, analysis
├── ideas.py             # Video-idea extraction + weekly ideas.md backlog
├── tts_service.py       # Gemini TTS
├── podcast.py           # On-demand podcast generation from a report
├── telegram_sender.py   # Telegram messages / file / audio
├── config.py            # Defaults & environment configuration
├── utils.py             # Dated run folders, report/raw/LLM-input saving, parsing
├── pyproject.toml       # Dependencies (uv)
├── docker/              # Dockerfile + docker-compose.yml
└── outputs/             # Reports & weekly ideas (see Output Layout)
```

| Component | Purpose |
|---|---|
| `app.py` | Gradio web UI, four tabs |
| `workflow.py` | Coordinates the full report pipeline |
| `ai_analyzer.py` | `build_run_model` (LiteLLM), fallback + retry, `analyze_sources` |
| `ideas.py` | `VideoIdea` extraction → weekly `ideas.md` |
| `podcast.py` | `generate_podcast_from_report`, run listing |
| `reddit_fetcher` / `twitter_fetcher` / `email_fetcher` | Data sources |
| `scheduler.py` | Daily runs, timezone-aware, survives restarts |

## 🐛 Troubleshooting

- **Container won't start / stale build**:
  ```bash
  docker compose -f docker/docker-compose.yml down
  docker compose -f docker/docker-compose.yml build --no-cache
  docker compose -f docker/docker-compose.yml up -d
  ```
- **Gemini 503 / "high demand"**: handled by retry + OpenRouter fallback. Set `OPENROUTER_API_KEY` to enable it.
- **OpenRouter returns an invalid/empty response**: enable the free-model data policy (link above), or switch `OPENROUTER_FALLBACK_MODEL` to a smaller, more reliable free model.
- **Twitter source skipped**: TwitterAPI.io [shut down](https://twitterapi.io/) on 2026-12-19. Leave X disabled or set `TWITTER_API_BASE_URL` and replace `TWITTER_API_KEY` with a key issued by that provider. Check pricing and support for `/twitter/user/last_tweets` and `/twitter/tweet/advanced_search` with the `X-API-Key` header. The fetcher reads one page per handle or query.
- **No video ideas in `ideas.md`**: some models can't do structured output — the report is still saved; try a tool-calling-capable model (e.g. Gemini).

## 🙋 Support

- **YouTube**: https://www.youtube.com/@LukaszGawendaAI
- **Issues**: open a GitHub issue
- **Logs**: `docker compose -f docker/docker-compose.yml logs -f`

## 📝 License

MIT License — see LICENSE.

---

**Built with ❤️ by Lukasz Gawenda** | Powered by PydanticAI + LiteLLM, Gemini, and OpenRouter
