"""
Utility helper functions.
"""
import os
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional
from config import OUTPUTS_DIR, SCHEDULER_DIR

def ensure_outputs_dir():
    """Ensure outputs directory exists."""
    # Just create if missing - don't try to chmod volume mounts
    Path(OUTPUTS_DIR).mkdir(exist_ok=True, parents=True)
    Path(SCHEDULER_DIR).mkdir(exist_ok=True, parents=True)  #


def get_dated_run_folder(profile_slug: str = "", now: Optional[datetime] = None) -> Path:
    """
    Build (and create) a date-organized run folder:

        outputs/<profile>/<YYYY-MM>/week-<n>/run_<YYYY-MM-DD_HH-MM-SS>/

    where week-<n> is the week-of-month (1-5), so a week's runs sit together for
    easy weekly review. The weekly ideas file lives one level up, in week-<n>/.
    An empty profile_slug keeps the old profile-less layout.
    """
    now = now or datetime.now()
    week_of_month = (now.day - 1) // 7 + 1
    timestamp = now.strftime("%Y-%m-%d_%H-%M-%S")
    base = Path(OUTPUTS_DIR) / profile_slug if profile_slug else Path(OUTPUTS_DIR)
    run_folder = base / now.strftime("%Y-%m") / f"week-{week_of_month}" / f"run_{timestamp}"
    run_folder.mkdir(exist_ok=True, parents=True)
    return run_folder


def save_analysis_to_file(
    analysis: str,
    subreddit_config: Dict[str, int],
    time_filter: str,
    model: str,
    raw_reddit_data: str = None,
    run_folder: Optional[Path] = None,
    profile_slug: str = "",
    report_title: str = "🧠 Content Research Report",
) -> tuple[str, str, Path]:
    """
    Save the AI analysis as a Markdown report in a date-organized run folder.

    Returns:
        tuple: (path_to_report_md, path_to_raw_data_file, run_folder)
        path_to_raw_data_file is None when there is no raw Reddit data.
    """
    ensure_outputs_dir()

    # Use provided folder or create a new date-organized one
    if run_folder is None:
        run_folder = get_dated_run_folder(profile_slug)

    # File paths within the run folder
    report_filename = run_folder / "report.md"
    raw_data_filename = run_folder / "raw_data.txt"

    try:
        # Count posts from raw data
        num_posts = raw_reddit_data.count("LINK: https://reddit.com") if raw_reddit_data else 0

        # Save Markdown report (metadata header, then "---" separator, then body).
        # The "---\n\n" marker is relied on by the podcast narration (header strip).
        with open(report_filename, "w", encoding="utf-8") as f:
            f.write(f"# {report_title}\n\n")
            f.write(f"- **Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write(f"- **Time Filter:** {time_filter}\n")
            f.write(f"- **Model:** {model}\n")
            f.write(f"- **Reddit Posts:** {num_posts}\n")
            f.write(f"- **Subreddits:** {', '.join(subreddit_config.keys())}\n\n")
            f.write("---\n\n")
            f.write(analysis)

        print(f"💾 Report saved: {report_filename}")

        # Save raw Reddit data (optional — Reddit may have been skipped or failed)
        if raw_reddit_data:
            with open(raw_data_filename, "w", encoding="utf-8") as f:
                f.write(raw_reddit_data)
            print(f"💾 Raw data saved: {raw_data_filename}")
            return str(report_filename), str(raw_data_filename), run_folder

        return str(report_filename), None, run_folder

    except IOError as e:
        print(f"❌ Failed to save files: {e}")
        return None, None, None


def parse_subreddit_config(config_string: str) -> Dict[str, int]:
    """
    Parse subreddit configuration string.
    
    Format: "SubredditName:PostLimit, SubredditName2:PostLimit"
    Example: "LocalLLaMA:10, artificial:5"
    
    Returns:
        Dict[str, int]: Dictionary of subreddit names to post limits
    """
    subreddit_dict = {}
    
    for pair in config_string.split(','):
        pair = pair.strip()
        if ':' in pair:
            name, limit = pair.split(':', 1)
            try:
                subreddit_dict[name.strip()] = int(limit.strip())
            except ValueError:
                print(f"⚠️ Invalid limit for {name}: {limit}")
    
    return subreddit_dict


def format_subreddit_config(config_dict: Dict[str, int]) -> str:
    """
    Format subreddit dictionary to string.
    
    Returns:
        str: Formatted string like "LocalLLaMA:10, artificial:5"
    """
    return ", ".join(f"{name}:{limit}" for name, limit in config_dict.items())


def get_env_variable(name: str, required: bool = True) -> str:
    """
    Get environment variable with validation.
    
    Args:
        name: Environment variable name
        required: If True, raises error if not found
        
    Returns:
        str: Environment variable value or None
    """
    value = os.getenv(name)
    
    if required and not value:
        raise ValueError(f"Missing required environment variable: {name}")
    
    return value


def validate_environment():
    """
    Validate all required environment variables are set.
    
    Returns:
        tuple: (bool, list) - (is_valid, missing_vars)
    """
    required_vars = [
        "REDDIT_CLIENT_ID",
        "REDDIT_CLIENT_SECRET",
        "TELEGRAM_BOT_TOKEN",
        "TELEGRAM_CHAT_ID"
    ]
    
    missing = [var for var in required_vars if not os.getenv(var)]
    
    return len(missing) == 0, missing


def save_llm_input(
    reddit_data: Optional[str],
    email_data: Optional[str],
    system_prompt: str,
    user_prompt: str,
    model: str,
    combined_content: str,
    run_folder: Path,  # ✅ Now required, not optional
    twitter_data: Optional[str] = None,
    extra_sources: Optional[Dict[str, str]] = None,
) -> str:
    """Save the exact input that will be sent to the LLM.

    extra_sources maps a source name (e.g. "GITHUB") to its formatted text block.
    """
    extra_sources = {k: v for k, v in (extra_sources or {}).items() if v}
    filename = run_folder / "llm_input.txt"

    with open(filename, 'w', encoding='utf-8') as f:
        f.write("LLM INPUT - EXACT PAYLOAD FOR ANALYSIS\n\n")
        f.write(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write(f"Model: {model}\n")
        f.write(f"Reddit Data Length: {len(reddit_data) if reddit_data else 0:,} characters\n")
        f.write(f"Twitter Data Length: {len(twitter_data) if twitter_data else 0:,} characters\n")
        f.write(f"Email Data Length: {len(email_data) if email_data else 0:,} characters\n")
        for name, content in extra_sources.items():
            f.write(f"{name.title()} Data Length: {len(content):,} characters\n")
        f.write(f"Combined Length: {len(combined_content):,} characters\n")
        f.write(f"Has Twitter Data: {'Yes' if twitter_data else 'No'}\n")
        f.write(f"Has Email Data: {'Yes' if email_data else 'No'}\n\n")
        f.write("---\n\n")

        f.write("SYSTEM PROMPT:\n\n")
        f.write(system_prompt)
        f.write("\n\n---\n\n")

        f.write("USER PROMPT:\n\n")
        f.write(user_prompt)
        f.write("\n\n---\n\n")

        if reddit_data:
            f.write("REDDIT DATA:\n\n")
            f.write(reddit_data)
            f.write("\n\n")

        if twitter_data:
            f.write("---\n\nTWITTER DATA:\n\n")
            f.write(twitter_data)
            f.write("\n\n")

        if email_data:
            f.write("---\n\nEMAIL DATA:\n\n")
            f.write(email_data)
            f.write("\n\n")

        for name, content in extra_sources.items():
            f.write(f"---\n\n{name.upper()} DATA:\n\n")
            f.write(content)
            f.write("\n\n")

        f.write("---\n\nFINAL COMBINED CONTENT:\n\n")
        f.write(combined_content)

    print(f"💾 Saved LLM input to: {filename}")
    return str(filename)


def save_json_data(data: List[Dict], run_folder: Path, filename: str) -> str:
    """
    Save a list of raw source dicts to a JSON file in the run folder
    (used for github.json / hackernews.json / arxiv.json).

    Returns:
        Path to saved file
    """
    import json

    filepath = run_folder / filename

    with open(filepath, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

    print(f"💾 Saved {filename} to: {filepath}")
    return str(filepath)


def save_twitter_data(tweets: List[Dict], run_folder: Path) -> str:
    """
    Save raw tweet data to a JSON file.

    Args:
        tweets: List of normalized tweet dictionaries
        run_folder: Folder to save to (required)

    Returns:
        Path to saved file
    """
    import json

    filename = run_folder / "twitter.json"

    with open(filename, 'w', encoding='utf-8') as f:
        json.dump(tweets, f, indent=2, ensure_ascii=False)

    print(f"💾 Saved Twitter data to: {filename}")
    return str(filename)


def save_email_data(emails: List[Dict[str, str]], run_folder: Path) -> str:
    """
    Save raw email data to JSON file.
    
    Args:
        emails: List of email dictionaries
        run_folder: Folder to save to (required)
    
    Returns:
        Path to saved file
    """
    import json
    
    filename = run_folder / "emails.json"
    
    with open(filename, 'w', encoding='utf-8') as f:
        json.dump(emails, f, indent=2, ensure_ascii=False)
    
    print(f"💾 Saved email data to: {filename}")
    return str(filename)