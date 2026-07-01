"""
Main workflow that orchestrates multi-source fetching (Reddit, Twitter/X,
email), AI analysis, and notifications. Podcast/TTS generation is decoupled —
see podcast.py.
"""
import os
from typing import List, Optional
import asyncpraw
import httpx
from dotenv import load_dotenv

from reddit_fetcher import fetch_all_reddit_data
from twitter_fetcher import fetch_all_twitter_data
from ai_analyzer import analyze_sources
from telegram_sender import send_analysis_results, send_error_notification
from utils import (
    save_analysis_to_file,
    validate_environment,
    save_email_data,
    save_twitter_data,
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
    # AI generation
    max_output_tokens: int = 8192,
    temperature: float = 1.0,
    top_p: float = 0.95,
    top_k: int = 64,
    thinking_budget: int = 8192,
) -> tuple[str, Optional[str], Optional[str], Optional[str]]:
    """
    Complete report workflow across Reddit + optional Twitter/X + optional email.

    Returns:
        tuple: (analysis_file, raw_data_file, email_data_file, llm_input_file)
        On error, analysis_file holds the error message and the rest are None.
    """

    print("🤖 NEWS AGENT - WORKFLOW START")

    # Validate subreddit_config
    if not isinstance(subreddit_config, dict):
        error_msg = f"❌ subreddit_config must be a dict, got {type(subreddit_config)}"
        print(error_msg)
        return error_msg, None, None, None

    if not subreddit_config:
        error_msg = "❌ subreddit_config is empty"
        print(error_msg)
        return error_msg, None, None, None

    print(f"📊 Subreddits: {list(subreddit_config.keys())}")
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
            # === STEP 1: FETCH REDDIT DATA ===
            print("\n📡 Fetching Reddit data...")
            reddit_data, raw_reddit_data = await fetch_all_reddit_data(
                reddit_client=reddit_client,
                subreddit_config=subreddit_config,
                time_filter=time_filter,
                top_comments=top_comments,
                replies_per_comment=replies_per_comment
            )

            if not reddit_data:
                raise ValueError("No posts found")

            print(f"✅ Fetched {len(raw_reddit_data)} characters of Reddit data")

            reddit_source = SourceResult(
                name="reddit",
                content=raw_reddit_data,
                raw=raw_reddit_data,
                count=raw_reddit_data.count("LINK: https://reddit.com"),
            )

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

            # === STEP 3: ANALYZE WITH AI ===
            print("\n🤖 Analyzing with AI...")

            combined_content = combine_sources([reddit_source, twitter_source, email_source])
            enabled_sources = [s.name for s in (reddit_source, twitter_source, email_source) if s.enabled and s.content]
            print(f"📚 Sources included: {', '.join(enabled_sources)}")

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
                raw_reddit_data=raw_reddit_data
            )

            if not analysis_file or not raw_data_file:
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
                run_folder=run_folder
            )

            # Save raw Twitter data (if any)
            if twitter_source.enabled and twitter_source.raw:
                save_twitter_data(twitter_source.raw, run_folder=run_folder)

            # Save email data (if any)
            email_data_file = None
            if emails:
                email_data_file = save_email_data(emails, run_folder=run_folder)

            # === STEP 4b: EXTRACT VIDEO IDEAS -> WEEKLY BACKLOG (best-effort) ===
            try:
                from ideas import extract_video_ideas, append_weekly_ideas
                video_ideas = await extract_video_ideas(
                    analysis, model,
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
                    num_posts=reddit_source.count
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
