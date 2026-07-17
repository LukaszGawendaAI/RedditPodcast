"""
Main workflow that orchestrates multi-source fetching (Reddit, Twitter/X,
email, GitHub releases, Hacker News, arXiv), AI analysis, and notifications.
Podcast/TTS generation is decoupled — see podcast.py.

Runs are profile-based (see profiles.py): the profile provides the report
title, Telegram label, output subfolder and ideas-extraction behavior, while
prompts and source lists stay explicit parameters so the UI/scheduler can
override them per run.
"""
import os
from typing import List, Optional
import asyncpraw
import httpx
from dotenv import load_dotenv

from reddit_fetcher import fetch_all_reddit_data
from twitter_fetcher import fetch_all_twitter_data
from github_fetcher import fetch_all_github_data
from hackernews_fetcher import fetch_all_hackernews_data
from arxiv_fetcher import fetch_all_arxiv_data
from ai_analyzer import analyze_sources
from telegram_sender import send_analysis_results, send_error_notification
from profiles import get_profile
from utils import (
    save_analysis_to_file,
    validate_environment,
    save_email_data,
    save_twitter_data,
    save_json_data,
    save_llm_input,
)
from email_fetcher import EmailFetcher
from sources import SourceResult, combine_sources

# Load environment variables
load_dotenv()


async def run_complete_workflow(
    subreddit_config: dict[str, int],
    time_filter: str,
    top_comments: int,
    replies_per_comment: int,
    model: str,
    system_prompt: str,
    user_prompt: str,
    send_to_telegram: bool = False,
    profile_slug: str = "youtube",
    # Twitter / X (optional)
    fetch_twitter: bool = False,
    twitter_handles: Optional[List[str]] = None,
    twitter_queries: Optional[List[str]] = None,
    twitter_max_tweets: int = 20,
    twitter_hours_back: int = 24,
    # Email (optional)
    fetch_emails: bool = False,
    email_address: Optional[str] = None,
    email_password: Optional[str] = None,
    allowed_senders: Optional[List[str]] = None,
    email_hours_back: int = 24,
    max_emails: int = 20,
    # GitHub releases (optional)
    fetch_github: bool = False,
    github_repos: Optional[List[str]] = None,
    github_hours_back: int = 48,
    # Hacker News (optional)
    fetch_hackernews: bool = False,
    hackernews_queries: Optional[List[str]] = None,
    hackernews_hours_back: int = 24,
    hackernews_min_points: int = 10,
    # arXiv (optional)
    fetch_arxiv: bool = False,
    arxiv_queries: Optional[List[str]] = None,
    arxiv_categories: Optional[List[str]] = None,
    arxiv_hours_back: int = 48,
    # AI generation
    max_output_tokens: int = 8192,
    temperature: float = 1.0,
    top_p: float = 0.95,
    top_k: int = 64,
    thinking_budget: int = 8192,
) -> tuple[str, Optional[str], Optional[str], Optional[str]]:
    """
    Complete report workflow across Reddit + optional Twitter/X, email,
    GitHub releases, Hacker News, and arXiv sources.

    The run fails only when NO source returns content — a single flaky source
    (including Reddit) degrades gracefully so scheduled runs still deliver.

    Returns:
        tuple: (analysis_file, raw_data_file, email_data_file, llm_input_file)
        On error, analysis_file holds the error message and the rest are None.
    """

    profile = get_profile(profile_slug)
    print(f"🤖 NEWS AGENT - WORKFLOW START (profile: {profile.slug})")

    # Validate subreddit_config (an empty dict means "skip Reddit")
    if not isinstance(subreddit_config, dict):
        error_msg = f"❌ subreddit_config must be a dict, got {type(subreddit_config)}"
        print(error_msg)
        return error_msg, None, None, None

    if subreddit_config:
        print(f"📊 Subreddits: {list(subreddit_config.keys())}")
    else:
        print("ℹ️ No subreddits configured — skipping Reddit source")
    print(f"⏰ Time Filter: {time_filter}")

    # Validate environment
    is_valid, missing_vars = validate_environment()
    if not is_valid:
        error_msg = f"Missing required environment variables: {', '.join(missing_vars)}"
        print(f"❌ {error_msg}")
        return error_msg, None, None, None

    # Initialize clients
    async with httpx.AsyncClient(timeout=300) as http_client:
        reddit_client = asyncpraw.Reddit(
            client_id=os.getenv("REDDIT_CLIENT_ID"),
            client_secret=os.getenv("REDDIT_CLIENT_SECRET"),
            user_agent="news-agent/3.0"
        )

        try:
            # === STEP 1: FETCH REDDIT DATA (degrades gracefully) ===
            reddit_source = SourceResult(name="reddit", enabled=False)
            raw_reddit_data = None
            if subreddit_config:
                print("\n📡 Fetching Reddit data...")
                try:
                    reddit_data, raw_reddit_data = await fetch_all_reddit_data(
                        reddit_client=reddit_client,
                        subreddit_config=subreddit_config,
                        time_filter=time_filter,
                        top_comments=top_comments,
                        replies_per_comment=replies_per_comment
                    )
                    if reddit_data:
                        print(f"✅ Fetched {len(raw_reddit_data)} characters of Reddit data")
                        reddit_source = SourceResult(
                            name="reddit",
                            content=raw_reddit_data,
                            raw=raw_reddit_data,
                            count=raw_reddit_data.count("LINK: https://reddit.com"),
                            enabled=True,
                        )
                except Exception as e:
                    print(f"⚠️ Reddit fetch failed — continuing with other sources: {e}")
                    raw_reddit_data = None

            # === STEP 1b: FETCH TWITTER/X DATA (OPTIONAL) ===
            twitter_source = SourceResult(name="twitter", enabled=False)
            if fetch_twitter:
                print("\n🐦 Fetching Twitter/X data...")
                twitter_content, tweets = await fetch_all_twitter_data(
                    http_client=http_client,
                    handles=twitter_handles,
                    queries=twitter_queries,
                    max_tweets=twitter_max_tweets,
                    hours_back=twitter_hours_back,
                )
                if twitter_content:
                    twitter_source = SourceResult(
                        name="twitter",
                        content=twitter_content,
                        raw=tweets,
                        count=len(tweets),
                        enabled=True,
                    )
                    print(f"✅ Fetched {len(tweets)} tweet(s)")
                else:
                    print("⚠️ No tweets fetched (or Twitter not configured)")

            # === STEP 2: FETCH EMAILS (OPTIONAL) ===
            email_source = SourceResult(name="email", enabled=False)
            emails = None
            if fetch_emails and email_address and email_password and allowed_senders:
                print("\n📧 Fetching emails...")

                fetcher = EmailFetcher(
                    email_address=email_address,
                    password=email_password
                )

                emails = fetcher.fetch_emails(
                    allowed_senders=allowed_senders,
                    hours_back=email_hours_back,
                    max_emails=max_emails
                )

                if emails:
                    email_content = fetcher.format_emails_for_analysis(
                        emails,
                        max_length_per_email=10000
                    )
                    email_source = SourceResult(
                        name="email",
                        content=email_content,
                        raw=emails,
                        count=len(emails),
                        enabled=True,
                    )
                    print(f"✅ Fetched {len(emails)} email(s)")
                else:
                    print("⚠️ No emails found")
                    emails = None

            # === STEP 2b: FETCH GITHUB RELEASES (OPTIONAL) ===
            github_source = SourceResult(name="github", enabled=False)
            if fetch_github:
                print("\n🐙 Fetching GitHub releases...")
                github_content, releases = await fetch_all_github_data(
                    http_client=http_client,
                    repos=github_repos,
                    hours_back=github_hours_back,
                )
                if github_content:
                    github_source = SourceResult(
                        name="github",
                        content=github_content,
                        raw=releases,
                        count=len(releases),
                        enabled=True,
                    )
                else:
                    print("⚠️ No GitHub releases fetched (or GitHub not configured)")

            # === STEP 2c: FETCH HACKER NEWS (OPTIONAL) ===
            hackernews_source = SourceResult(name="hackernews", enabled=False)
            if fetch_hackernews:
                print("\n🗞 Fetching Hacker News data...")
                hn_content, stories = await fetch_all_hackernews_data(
                    http_client=http_client,
                    queries=hackernews_queries,
                    hours_back=hackernews_hours_back,
                    min_points=hackernews_min_points,
                )
                if hn_content:
                    hackernews_source = SourceResult(
                        name="hackernews",
                        content=hn_content,
                        raw=stories,
                        count=len(stories),
                        enabled=True,
                    )
                else:
                    print("⚠️ No HN stories fetched (or HN not configured)")

            # === STEP 2d: FETCH ARXIV PAPERS (OPTIONAL) ===
            arxiv_source = SourceResult(name="arxiv", enabled=False)
            if fetch_arxiv:
                print("\n📄 Fetching arXiv papers...")
                arxiv_content, papers = await fetch_all_arxiv_data(
                    http_client=http_client,
                    queries=arxiv_queries,
                    categories=arxiv_categories,
                    hours_back=arxiv_hours_back,
                )
                if arxiv_content:
                    arxiv_source = SourceResult(
                        name="arxiv",
                        content=arxiv_content,
                        raw=papers,
                        count=len(papers),
                        enabled=True,
                    )
                else:
                    print("⚠️ No arXiv papers fetched (or arXiv not configured)")

            # === STEP 3: ANALYZE WITH AI ===
            print("\n🤖 Analyzing with AI...")

            all_sources = [
                reddit_source, twitter_source, email_source,
                github_source, hackernews_source, arxiv_source,
            ]
            combined_content = combine_sources(all_sources)
            enabled_sources = [s.name for s in all_sources if s.enabled and s.content]
            print(f"📚 Sources included: {', '.join(enabled_sources) or 'none'}")

            if not combined_content.strip():
                raise ValueError("No content fetched from any source")

            analysis = await analyze_sources(
                combined_data=combined_content,
                user_prompt=user_prompt,
                system_prompt=system_prompt,
                model=model,
                reddit_client=reddit_client,
                http_client=http_client,
                max_output_tokens=max_output_tokens,
                temperature=temperature,
                top_p=top_p,
                top_k=top_k,
                thinking_budget=thinking_budget
            )

            if not analysis or len(analysis) < 100:
                raise ValueError("Analysis too short or empty")

            # === STEP 4: SAVE ALL FILES TO SINGLE RUN FOLDER ===
            # Save analysis first - this creates the run folder
            analysis_file, raw_data_file, run_folder = save_analysis_to_file(
                analysis=analysis,
                subreddit_config=subreddit_config,
                time_filter=time_filter,
                model=model,
                raw_reddit_data=raw_reddit_data,
                profile_slug=profile.slug,
                report_title=profile.report_title,
            )

            if not analysis_file:
                raise ValueError("Failed to save analysis files")

            print(f"📁 Run folder: {run_folder}")

            # Save LLM input to same run folder
            llm_input_file = save_llm_input(
                reddit_data=raw_reddit_data,
                twitter_data=twitter_source.content if twitter_source.enabled else None,
                email_data=email_source.content if email_source.enabled else None,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                model=model,
                combined_content=combined_content,
                run_folder=run_folder,
                extra_sources={
                    s.name: s.content
                    for s in (github_source, hackernews_source, arxiv_source)
                    if s.enabled and s.content
                },
            )

            # Save raw Twitter data (if any)
            if twitter_source.enabled and twitter_source.raw:
                save_twitter_data(twitter_source.raw, run_folder=run_folder)

            # Save email data (if any)
            email_data_file = None
            if emails:
                email_data_file = save_email_data(emails, run_folder=run_folder)

            # Save raw data of the new sources (if any)
            for source in (github_source, hackernews_source, arxiv_source):
                if source.enabled and source.raw:
                    save_json_data(source.raw, run_folder=run_folder, filename=f"{source.name}.json")

            # === STEP 4b: EXTRACT VIDEO IDEAS -> WEEKLY BACKLOG (best-effort) ===
            if profile.ideas_enabled:
                try:
                    from ideas import extract_video_ideas, append_weekly_ideas
                    video_ideas = await extract_video_ideas(
                        analysis, model,
                        system_prompt=profile.ideas_system_prompt,
                        max_output_tokens=max_output_tokens,
                        temperature=temperature, top_p=top_p, top_k=top_k,
                        thinking_budget=thinking_budget,
                    )
                    append_weekly_ideas(run_folder, video_ideas, run_folder.name)
                except Exception as e:
                    print(f"⚠️ Skipping video-ideas step: {e}")

            # === STEP 5: SEND TO TELEGRAM (OPTIONAL) ===
            if send_to_telegram:
                print("\n📱 Sending results to Telegram...")
                telegram_success = await send_analysis_results(
                    analysis_file=analysis_file,
                    subreddit_config=subreddit_config,
                    time_filter=time_filter,
                    num_posts=reddit_source.count,
                    label=profile.telegram_label,
                    extra_counts={
                        s.name: s.count
                        for s in (twitter_source, email_source, github_source,
                                  hackernews_source, arxiv_source)
                        if s.enabled and s.count
                    },
                )

                if telegram_success:
                    print("✅ Results sent to Telegram")
                else:
                    print("⚠️ Failed to send to Telegram")

            print("\n✅ WORKFLOW COMPLETE!")
            print(f"📁 All files saved to: {run_folder}")

            return analysis_file, raw_data_file, email_data_file, llm_input_file

        except Exception as e:
            error_msg = f"Error during workflow: {str(e)}"
            print(f"❌ {error_msg}")

            if send_to_telegram:
                await send_error_notification(error_msg)

            import traceback
            traceback.print_exc()

            return error_msg, None, None, None

        finally:
            await reddit_client.close()


def _build_profile_kwargs(profile_slug: str, model: Optional[str] = None) -> dict:
    """Build run_complete_workflow kwargs entirely from a profile's defaults."""
    from config import DEFAULT_MODEL, DEFAULT_TOP_COMMENTS, DEFAULT_REPLIES_PER_COMMENT

    profile = get_profile(profile_slug)
    return dict(
        subreddit_config=dict(profile.subreddit_config),
        time_filter="day",
        top_comments=DEFAULT_TOP_COMMENTS,
        replies_per_comment=DEFAULT_REPLIES_PER_COMMENT,
        model=model or DEFAULT_MODEL,
        system_prompt=profile.system_prompt,
        user_prompt=profile.user_prompt,
        profile_slug=profile.slug,
        fetch_twitter=profile.twitter_enabled,
        twitter_handles=list(profile.twitter_handles),
        twitter_queries=list(profile.twitter_queries),
        fetch_emails=profile.email_enabled,
        email_address=os.getenv("EMAIL_ADDRESS"),
        email_password=os.getenv("EMAIL_PASSWORD"),
        allowed_senders=list(profile.allowed_senders),
        fetch_github=profile.github_enabled,
        github_repos=list(profile.github_repos),
        github_hours_back=profile.github_hours_back,
        fetch_hackernews=profile.hackernews_enabled,
        hackernews_queries=list(profile.hackernews_queries),
        hackernews_hours_back=profile.hackernews_hours_back,
        hackernews_min_points=profile.hackernews_min_points,
        fetch_arxiv=profile.arxiv_enabled,
        arxiv_queries=list(profile.arxiv_queries),
        arxiv_categories=list(profile.arxiv_categories),
        arxiv_hours_back=profile.arxiv_hours_back,
    )


if __name__ == "__main__":
    # CLI for testing / running a profile without the UI:
    #   uv run python workflow.py --profile inference [--telegram] [--model gemini-2.5-flash]
    import argparse
    import asyncio

    from profiles import PROFILES

    parser = argparse.ArgumentParser(description="Run a report workflow for a profile")
    parser.add_argument("--profile", default="youtube", choices=sorted(PROFILES.keys()))
    parser.add_argument("--telegram", action="store_true", help="Send results to Telegram")
    parser.add_argument("--model", default=None, help="Override the default model")
    args = parser.parse_args()

    kwargs = _build_profile_kwargs(args.profile, model=args.model)
    kwargs["send_to_telegram"] = args.telegram

    result = asyncio.run(run_complete_workflow(**kwargs))
    print(f"\nResult: {result[0]}")
