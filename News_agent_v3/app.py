"""
Main Gradio application: tabbed interface for running reports, scheduling,
generating podcasts on demand, and browsing past reports.
"""
from pathlib import Path

import gradio as gr
from datetime import datetime

from workflow import run_complete_workflow
from scheduler import scheduler, initialize_scheduler
from utils import parse_subreddit_config, format_subreddit_config
from tts_service import TTSInference
from podcast import list_report_runs, generate_podcast_from_report
from config import (
    OUTPUTS_DIR,
    DEFAULT_SUBREDDIT_CONFIG,
    DEFAULT_TIME_FILTER,
    DEFAULT_TOP_COMMENTS,
    DEFAULT_REPLIES_PER_COMMENT,
    DEFAULT_MODEL,
    DEFAULT_SYSTEM_PROMPT,
    DEFAULT_USER_PROMPT,
    DEFAULT_SCHEDULE_HOUR,
    DEFAULT_SCHEDULE_MINUTE,
    EMAIL_ADDRESS,
    EMAIL_PASSWORD,
    DEFAULT_ALLOWED_SENDERS,
    DEFAULT_EMAIL_HOURS_BACK,
    DEFAULT_MAX_EMAILS,
    OPENROUTER_FALLBACK_MODEL,
    TWITTER_API_KEY,
    DEFAULT_TWITTER_HANDLES,
    DEFAULT_TWITTER_QUERIES,
    DEFAULT_TWITTER_MAX_TWEETS,
    DEFAULT_TWITTER_HOURS_BACK,
    DEFAULT_MAX_OUTPUT_TOKENS,
    DEFAULT_TEMPERATURE,
    DEFAULT_TOP_P,
    DEFAULT_TOP_K,
    DEFAULT_THINKING_BUDGET,
    MODEL_MAX_TOKENS,
)

TTS_MODELS = ["gemini-2.5-flash-preview-tts", "gemini-2.5-pro-preview-tts"]


def _split_csv(value: str):
    """Parse a comma-separated string into a clean list."""
    return [v.strip() for v in (value or "").split(",") if v.strip()]


# =============================================================================
# MANUAL ANALYSIS
# =============================================================================

async def run_manual_analysis(
    subreddit_config: str,
    time_filter: str,
    top_comments: int,
    replies_per_comment: int,
    model: str,
    system_prompt: str,
    user_prompt: str,
    send_to_telegram: bool,
    fetch_twitter: bool,
    twitter_handles: str,
    twitter_queries: str,
    twitter_max: int,
    twitter_hours: int,
    fetch_emails: bool,
    email_address: str,
    email_password: str,
    allowed_senders: str,
    email_hours_back: int,
    max_emails: int,
    max_output_tokens: int,
    temperature: float,
    top_p: float,
    top_k: int,
    thinking_budget: int
):
    """Run a report from the Gradio UI."""

    subreddit_dict = parse_subreddit_config(subreddit_config)

    if not subreddit_dict:
        return "❌ Invalid subreddit configuration. Use format: SubredditName:PostLimit", None, None, None, None, None

    sender_list = _split_csv(allowed_senders) if fetch_emails else None

    analysis_file, raw_data_file, email_file, llm_input_file = await run_complete_workflow(
        subreddit_config=subreddit_dict,
        time_filter=time_filter,
        top_comments=int(top_comments),
        replies_per_comment=int(replies_per_comment),
        model=model,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        send_to_telegram=send_to_telegram,
        fetch_twitter=fetch_twitter,
        twitter_handles=_split_csv(twitter_handles) if fetch_twitter else None,
        twitter_queries=_split_csv(twitter_queries) if fetch_twitter else None,
        twitter_max_tweets=int(twitter_max),
        twitter_hours_back=int(twitter_hours),
        fetch_emails=fetch_emails,
        email_address=email_address if fetch_emails else None,
        email_password=email_password if fetch_emails else None,
        allowed_senders=sender_list,
        email_hours_back=int(email_hours_back),
        max_emails=int(max_emails),
        max_output_tokens=int(max_output_tokens),
        temperature=float(temperature),
        top_p=float(top_p),
        top_k=int(top_k),
        thinking_budget=int(thinking_budget)
    )

    if analysis_file and analysis_file.endswith((".md", ".txt")):
        try:
            with open(analysis_file, 'r', encoding='utf-8') as f:
                content = f.read()

            result_msg = f"✅ Report complete!\n📄 Report: {analysis_file}\n📊 Raw Data: {raw_data_file}"
            if email_file:
                result_msg += f"\n📧 Emails: {email_file}"
            if llm_input_file:
                result_msg += f"\n🧠 LLM Input: {llm_input_file}"

            return result_msg, content, analysis_file, raw_data_file, email_file, llm_input_file
        except Exception as e:
            return f"✅ Files saved\n❌ Error reading files: {str(e)}", None, None, None, None, None
    else:
        return f"❌ {analysis_file}", None, None, None, None, None


# =============================================================================
# SCHEDULER
# =============================================================================

def enable_schedule(
    hour: int,
    minute: int,
    timezone: str,
    subreddit_config: str,
    time_filter: str,
    top_comments: int,
    replies_per_comment: int,
    model: str,
    system_prompt: str,
    user_prompt: str,
    fetch_twitter: bool,
    twitter_handles: str,
    twitter_queries: str,
    twitter_max: int,
    twitter_hours: int,
    fetch_emails: bool,
    email_address: str,
    email_password: str,
    allowed_senders: str,
    email_hours_back: int,
    max_emails: int,
    max_output_tokens: int,
    temperature: float,
    top_p: float,
    top_k: int,
    thinking_budget: int
):
    """Enable/update schedule using current form values."""

    config = {
        "subreddit_config": subreddit_config,
        "time_filter": time_filter,
        "top_comments": top_comments,
        "replies_per_comment": replies_per_comment,
        "model": model,
        "system_prompt": system_prompt,
        "user_prompt": user_prompt,
        "fetch_twitter": fetch_twitter,
        "twitter_handles": twitter_handles,
        "twitter_queries": twitter_queries,
        "twitter_max_tweets": twitter_max,
        "twitter_hours_back": twitter_hours,
        "fetch_emails": fetch_emails,
        "email_address": email_address if fetch_emails else None,
        "email_password": email_password if fetch_emails else None,
        "allowed_senders": allowed_senders,
        "email_hours_back": email_hours_back,
        "max_emails": max_emails,
        "max_output_tokens": max_output_tokens,
        "temperature": temperature,
        "top_p": top_p,
        "top_k": top_k,
        "thinking_budget": thinking_budget
    }

    success = scheduler.save_config(
        enabled=True,
        hour=int(hour),
        minute=int(minute),
        timezone=timezone,
        config=config
    )

    if success:
        scheduler.restart()
        status = get_schedule_status()
        return f"✅ Schedule enabled: Daily at {int(hour):02d}:{int(minute):02d} {timezone}\n{status}"
    else:
        return "❌ Failed to save schedule configuration"


def disable_schedule():
    """Disable schedule."""
    if scheduler.config_file.exists():
        config = scheduler.load_config()
        scheduler.save_config(
            enabled=False,
            hour=config.get('hour', 9),
            minute=config.get('minute', 0),
            timezone=config.get('timezone', 'Etc/UTC'),
            config=config.get('config', {})
        )

    scheduler.stop()
    return "🛑 Schedule disabled"


def get_schedule_status():
    """Get schedule status for display."""
    status = scheduler.get_status()

    if status['enabled'] and status['running']:
        return f"""✅ **Scheduler Active**
📅 Scheduled Time: {status['scheduled_time']} {status['timezone']}
⏰ Next Run: {status['next_run']}
🕐 Current Time: {status['current_time']}"""
    elif status['enabled']:
        return "⚠️ Schedule enabled but not running. Click 'Enable Schedule' to start."
    else:
        return "🛑 Scheduler is disabled"


# =============================================================================
# PODCAST (on-demand)
# =============================================================================

async def run_podcast(run_name, tts_model, voice_name, tone_instructions, send_to_telegram):
    """Generate a podcast from a selected past report."""
    if not run_name:
        return "❌ Select a report first", None

    try:
        audio_file = await generate_podcast_from_report(
            run_name=run_name,
            tts_model=tts_model,
            voice_name=voice_name,
            tone_instructions=tone_instructions or None,
            send_to_telegram=send_to_telegram,
        )
        return f"✅ Podcast generated:\n{audio_file}", audio_file
    except Exception as e:
        return f"❌ Failed to generate podcast: {str(e)}", None


def refresh_runs():
    """Refresh the list of report runs for dropdowns."""
    return gr.update(choices=list_report_runs())


# =============================================================================
# REPORTS BROWSER
# =============================================================================

def load_report(run_name):
    """Load a report's content and existence-guarded download files."""
    if not run_name:
        return "", None, None, None, None, None

    folder = Path(OUTPUTS_DIR) / run_name

    def _file(name):
        p = folder / name
        return str(p) if p.is_file() else None

    # New runs use report.md; legacy runs use analysis.txt
    report_path = folder / "report.md"
    if not report_path.is_file():
        report_path = folder / "analysis.txt"
    content = report_path.read_text(encoding="utf-8") if report_path.is_file() else "Report not found."

    return (
        content,
        str(report_path) if report_path.is_file() else None,
        _file("raw_data.txt"),
        _file("llm_input.txt"),
        _file("emails.json"),
        _file("twitter.json"),
    )


def list_weekly_ideas():
    """List week folders that have an ideas.md, newest first (relative to outputs/)."""
    outputs = Path(OUTPUTS_DIR)
    if not outputs.exists():
        return []
    rels = [f.parent.relative_to(outputs).as_posix() for f in outputs.rglob("ideas.md")]
    rels.sort(reverse=True)
    return rels


def load_weekly_ideas(week_rel):
    """Load a week's ideas.md content + download path."""
    if not week_rel:
        return "", None
    f = Path(OUTPUTS_DIR) / week_rel / "ideas.md"
    if not f.is_file():
        return "No ideas file found.", None
    return f.read_text(encoding="utf-8"), str(f)


def refresh_weekly_ideas():
    return gr.update(choices=list_weekly_ideas())


# =============================================================================
# GRADIO UI
# =============================================================================

def create_app():
    """Create the unified tabbed Gradio application."""

    # Get available TTS voices
    try:
        tts = TTSInference()
        available_voices = tts.get_available_voices()
    except Exception as e:
        print(f"⚠️ TTS not available: {e}")
        available_voices = ["Sadaltager", "Aoede", "Charon", "Fenrir", "Kore", "Puck"]

    # Detect system timezone
    try:
        local_tz = str(datetime.now().astimezone().tzinfo)
    except Exception:
        local_tz = "Etc/UTC"

    with gr.Blocks(
        title="News Agent",
        theme=gr.themes.Soft(),
        css="""
        * {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif !important;
        }
        textarea, input, .output-text {
            font-feature-settings: normal !important;
            text-rendering: optimizeLegibility !important;
        }
        """
    ) as demo:

        gr.Markdown("# 🤖 News Agent")
        gr.Markdown(
            "Daily AI news reports from Reddit, X/Twitter, and email newsletters. "
            "Run now or schedule, then generate a podcast from any report on demand."
        )

        with gr.Tabs():

            # =================================================================
            # TAB 1: RUN / SOURCES
            # =================================================================
            with gr.Tab("📰 Run / Sources"):
                with gr.Row():
                    with gr.Column():
                        gr.Markdown("### 📝 Analysis Configuration")

                        subreddit = gr.Textbox(
                            label="Subreddit Configuration",
                            value=format_subreddit_config(DEFAULT_SUBREDDIT_CONFIG),
                            placeholder="LocalLLaMA:10, artificial:5, MachineLearning:2",
                            info="Format: SubredditName:PostLimit, SubredditName2:PostLimit"
                        )

                        time_filter = gr.Dropdown(
                            label="Time Filter",
                            choices=["hour", "day", "week", "month", "year", "all"],
                            value=DEFAULT_TIME_FILTER.value,
                            info="Time period for top posts"
                        )

                        with gr.Row():
                            top_comments = gr.Number(
                                label="Top Comments", value=DEFAULT_TOP_COMMENTS,
                                minimum=1, maximum=10, step=1
                            )
                            replies = gr.Number(
                                label="Replies per Comment", value=DEFAULT_REPLIES_PER_COMMENT,
                                minimum=1, maximum=5, step=1
                            )

                        model = gr.Dropdown(
                            label="AI Model",
                            choices=[
                                "gemini-2.5-pro", "gemini-2.5-flash",
                                "openai:gpt-4o", "openai:gpt-4o-mini", "openai:gpt-5",
                                f"openrouter:{OPENROUTER_FALLBACK_MODEL}",
                            ],
                            value=DEFAULT_MODEL,
                            info="AI model for analysis (openrouter:* needs OPENROUTER_API_KEY)"
                        )

                        with gr.Accordion("⚙️ Generation Settings (Advanced)", open=False):
                            max_output_tokens = gr.Slider(
                                label="Max Output Tokens", minimum=1024, maximum=65535,
                                step=1024, value=DEFAULT_MAX_OUTPUT_TOKENS,
                                info="Maximum length of AI response"
                            )
                            temperature = gr.Slider(
                                label="Temperature", minimum=0.0, maximum=2.0, step=0.1,
                                value=DEFAULT_TEMPERATURE, info="Creativity (0=focused, 2=creative)"
                            )
                            with gr.Row():
                                top_p = gr.Slider(
                                    label="Top P", minimum=0.0, maximum=1.0, step=0.05,
                                    value=DEFAULT_TOP_P, info="Nucleus sampling"
                                )
                                top_k = gr.Slider(
                                    label="Top K", minimum=1, maximum=100, step=1,
                                    value=DEFAULT_TOP_K, info="Top-k sampling (Gemini only)"
                                )
                            thinking_budget = gr.Slider(
                                label="Thinking Budget (ms)", minimum=100, maximum=32768,
                                step=100, value=DEFAULT_THINKING_BUDGET,
                                info="Time budget for AI thinking (Gemini only)"
                            )

                        def update_max_tokens(model_name):
                            max_val = MODEL_MAX_TOKENS.get(model_name, 8192)
                            return gr.update(maximum=max_val, value=min(DEFAULT_MAX_OUTPUT_TOKENS, max_val))

                        model.change(fn=update_max_tokens, inputs=[model], outputs=[max_output_tokens])

                    with gr.Column():
                        gr.Markdown("### 🎯 Analysis Criteria")

                        system_prompt = gr.Textbox(
                            label="System Prompt", value=DEFAULT_SYSTEM_PROMPT,
                            lines=8, max_lines=8,
                            info="Instructions for how the AI should analyze",
                            show_copy_button=True, interactive=True
                        )
                        user_prompt = gr.Textbox(
                            label="User Prompt", value=DEFAULT_USER_PROMPT,
                            lines=8, max_lines=8,
                            info="Tell the AI what insights you're looking for",
                            show_copy_button=True, interactive=True
                        )
                        send_telegram = gr.Checkbox(
                            label="📱 Send results to Telegram", value=False,
                            info="Send analysis file to your Telegram bot"
                        )

                # === TWITTER / X SECTION ===
                gr.Markdown("### 🐦 X / Twitter Integration (Optional)")
                if not TWITTER_API_KEY:
                    gr.Markdown(
                        "> ⚠️ `TWITTER_API_KEY` is not set. Add it to your `.env` "
                        "(default provider: twitterapi.io) to enable this source."
                    )

                fetch_twitter = gr.Checkbox(
                    label="🐦 Fetch & Analyze Tweets", value=False,
                    info="Include X/Twitter posts in the report alongside Reddit"
                )
                with gr.Group(visible=False) as twitter_group:
                    twitter_handles = gr.Textbox(
                        label="Handles to Track",
                        value=", ".join(DEFAULT_TWITTER_HANDLES),
                        placeholder="OpenAI, AnthropicAI, GoogleDeepMind",
                        info="Comma-separated X handles (without @)"
                    )
                    twitter_queries = gr.Textbox(
                        label="Search Queries",
                        value=", ".join(DEFAULT_TWITTER_QUERIES),
                        placeholder="open source LLM, AI agents",
                        info="Comma-separated search terms"
                    )
                    with gr.Row():
                        twitter_max = gr.Number(
                            label="Max Tweets (per handle/query)",
                            value=DEFAULT_TWITTER_MAX_TWEETS, minimum=1, maximum=100, step=1
                        )
                        twitter_hours = gr.Number(
                            label="Hours Back", value=DEFAULT_TWITTER_HOURS_BACK,
                            minimum=1, maximum=720, step=1
                        )

                fetch_twitter.change(fn=lambda x: gr.update(visible=x), inputs=[fetch_twitter], outputs=[twitter_group])

                # === EMAIL SECTION ===
                gr.Markdown("### 📧 Email Newsletter Integration (Optional)")
                fetch_emails = gr.Checkbox(
                    label="📬 Fetch & Analyze AI News Emails", value=False,
                    info="Include email newsletters in analysis alongside Reddit data"
                )
                with gr.Group(visible=False) as email_group:
                    with gr.Row():
                        email_address = gr.Textbox(
                            label="Email Address", value=EMAIL_ADDRESS,
                            placeholder="your.email@gmail.com"
                        )
                        email_password = gr.Textbox(
                            label="App Password", value=EMAIL_PASSWORD,
                            type="password", info="Gmail App Password"
                        )
                    allowed_senders = gr.Textbox(
                        label="Allowed Senders",
                        value=", ".join(DEFAULT_ALLOWED_SENDERS),
                        placeholder="thebatch@deeplearning.ai, newsletter@openai.com",
                        info="Comma-separated list"
                    )
                    with gr.Row():
                        email_hours = gr.Number(
                            label="Hours Back", value=DEFAULT_EMAIL_HOURS_BACK,
                            minimum=1, maximum=8760, info="How many hours back to search (max 1 year)"
                        )
                        max_emails = gr.Number(
                            label="Max Emails", value=DEFAULT_MAX_EMAILS,
                            minimum=1, maximum=200, info="Maximum emails to fetch"
                        )

                fetch_emails.change(fn=lambda x: gr.update(visible=x), inputs=[fetch_emails], outputs=[email_group])

                # === RUN BUTTON + OUTPUT ===
                gr.Markdown("---")
                run_btn = gr.Button("▶️ Run Report Now", variant="primary", size="lg")
                result = gr.Textbox(label="Result", interactive=False, lines=3)

                content = gr.Textbox(
                    label="Analysis Output", interactive=False,
                    lines=20, max_lines=30, show_copy_button=True, visible=False
                )
                with gr.Row():
                    download = gr.File(label="📄 Analysis", visible=False)
                    raw_download = gr.File(label="📊 Raw Data", visible=False)
                    email_download = gr.File(label="📧 Emails", visible=False)
                    llm_download = gr.File(label="🧠 LLM Input", visible=False)

            # =================================================================
            # TAB 2: SCHEDULE
            # =================================================================
            with gr.Tab("⏰ Schedule"):
                gr.Markdown("### ⏰ Automatic Daily Schedule")
                gr.Markdown(f"**System Timezone:** {local_tz}")
                gr.Markdown(
                    "Scheduled runs use the source settings from the **Run / Sources** tab "
                    "and always send the report to Telegram. Podcasts are not generated "
                    "automatically — use the **Podcast** tab on demand."
                )

                with gr.Row():
                    with gr.Column():
                        with gr.Row():
                            schedule_hour = gr.Number(
                                label="Hour (24h)", value=DEFAULT_SCHEDULE_HOUR,
                                minimum=0, maximum=23, step=1
                            )
                            schedule_minute = gr.Number(
                                label="Minute", value=DEFAULT_SCHEDULE_MINUTE,
                                minimum=0, maximum=59, step=1
                            )
                        schedule_timezone = gr.Textbox(
                            label="Timezone", value=local_tz,
                            placeholder="America/New_York, Europe/London, Etc/UTC"
                        )
                        with gr.Row():
                            enable_btn = gr.Button("✅ Enable Schedule", variant="primary")
                            disable_btn = gr.Button("🛑 Disable Schedule", variant="stop")
                            refresh_btn = gr.Button("🔄 Refresh Status")
                    with gr.Column():
                        schedule_status = gr.Textbox(
                            label="Schedule Status", value=get_schedule_status(),
                            interactive=False, lines=5
                        )

            # =================================================================
            # TAB 3: PODCAST
            # =================================================================
            with gr.Tab("🎙️ Podcast"):
                gr.Markdown("### 🎙️ Generate Podcast from a Report")
                gr.Markdown("Pick a past report and synthesize an audio narration of it.")

                with gr.Row():
                    podcast_run = gr.Dropdown(
                        label="Report", choices=list_report_runs(),
                        info="Newest reports first"
                    )
                    podcast_refresh = gr.Button("🔄 Refresh List")

                with gr.Row():
                    podcast_tts_model = gr.Dropdown(
                        label="TTS Model", choices=TTS_MODELS, value=TTS_MODELS[0]
                    )
                    podcast_voice = gr.Dropdown(
                        label="Voice", choices=available_voices, value="Sadaltager"
                    )
                podcast_tone = gr.Textbox(
                    label="Voice Tone Instructions",
                    value="Speak in engaging and excited tone",
                    info="Instructions for voice tone/style"
                )
                podcast_telegram = gr.Checkbox(label="📱 Send podcast to Telegram", value=False)

                podcast_btn = gr.Button("🎙️ Generate Podcast", variant="primary", size="lg")
                podcast_status = gr.Textbox(label="Status", interactive=False, lines=3)
                podcast_audio = gr.Audio(label="Podcast Audio", visible=True)

            # =================================================================
            # TAB 4: REPORTS
            # =================================================================
            with gr.Tab("📚 Reports"):
                gr.Markdown("### 📚 Browse Past Reports")
                with gr.Row():
                    report_run = gr.Dropdown(
                        label="Report", choices=list_report_runs(), info="Newest reports first"
                    )
                    report_refresh = gr.Button("🔄 Refresh List")

                report_content = gr.Textbox(
                    label="Report", interactive=False, lines=24, max_lines=40, show_copy_button=True
                )
                with gr.Row():
                    report_analysis_dl = gr.File(label="📄 Report")
                    report_raw_dl = gr.File(label="📊 Raw Data")
                    report_llm_dl = gr.File(label="🧠 LLM Input")
                    report_email_dl = gr.File(label="📧 Emails")
                    report_twitter_dl = gr.File(label="🐦 Tweets")

                gr.Markdown("### 🎥 Weekly Video Ideas")
                gr.Markdown("One file per week, appended each run — open it or paste it into your AI to plan content.")
                with gr.Row():
                    ideas_week = gr.Dropdown(label="Week", choices=list_weekly_ideas(), info="Newest first")
                    ideas_refresh = gr.Button("🔄 Refresh List")
                ideas_content = gr.Textbox(
                    label="Video Ideas", interactive=False, lines=20, max_lines=40, show_copy_button=True
                )
                ideas_download = gr.File(label="🎥 ideas.md")

        # =====================================================================
        # EVENT HANDLERS
        # =====================================================================

        # --- Run report ---
        run_btn.click(
            fn=run_manual_analysis,
            inputs=[
                subreddit, time_filter, top_comments, replies,
                model, system_prompt, user_prompt, send_telegram,
                fetch_twitter, twitter_handles, twitter_queries, twitter_max, twitter_hours,
                fetch_emails, email_address, email_password, allowed_senders, email_hours, max_emails,
                max_output_tokens, temperature, top_p, top_k, thinking_budget
            ],
            outputs=[result, content, download, raw_download, email_download, llm_download]
        ).then(
            fn=lambda c, f, r, e, l: (
                gr.update(visible=c is not None),
                gr.update(visible=f is not None),
                gr.update(visible=r is not None),
                gr.update(visible=e is not None),
                gr.update(visible=l is not None)
            ),
            inputs=[content, download, raw_download, email_download, llm_download],
            outputs=[content, download, raw_download, email_download, llm_download]
        )

        # --- Schedule ---
        enable_btn.click(
            fn=enable_schedule,
            inputs=[
                schedule_hour, schedule_minute, schedule_timezone,
                subreddit, time_filter, top_comments, replies,
                model, system_prompt, user_prompt,
                fetch_twitter, twitter_handles, twitter_queries, twitter_max, twitter_hours,
                fetch_emails, email_address, email_password, allowed_senders, email_hours, max_emails,
                max_output_tokens, temperature, top_p, top_k, thinking_budget
            ],
            outputs=[schedule_status]
        )
        disable_btn.click(fn=disable_schedule, outputs=[schedule_status])
        refresh_btn.click(fn=get_schedule_status, outputs=[schedule_status])

        # --- Podcast ---
        podcast_refresh.click(fn=refresh_runs, outputs=[podcast_run])
        podcast_btn.click(
            fn=run_podcast,
            inputs=[podcast_run, podcast_tts_model, podcast_voice, podcast_tone, podcast_telegram],
            outputs=[podcast_status, podcast_audio]
        )

        # --- Reports browser ---
        report_refresh.click(fn=refresh_runs, outputs=[report_run])
        report_run.change(
            fn=load_report,
            inputs=[report_run],
            outputs=[report_content, report_analysis_dl, report_raw_dl, report_llm_dl, report_email_dl, report_twitter_dl]
        )

        # --- Weekly video ideas ---
        ideas_refresh.click(fn=refresh_weekly_ideas, outputs=[ideas_week])
        ideas_week.change(fn=load_weekly_ideas, inputs=[ideas_week], outputs=[ideas_content, ideas_download])

        gr.Markdown("""
        ---
        ### 📋 Quick Guide
        - **Run / Sources:** configure Reddit + optional X/Twitter + optional email, then run.
        - **Schedule:** run the report daily (always sent to Telegram; no audio).
        - **Podcast:** generate an audio narration from any past report.
        - **Reports:** browse and download past report files.
        """)

    return demo


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    initialize_scheduler()
    demo = create_app()
    demo.launch(
        server_name="0.0.0.0",
        server_port=7860,
        share=False
    )
