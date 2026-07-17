"""
Simple background scheduler for daily analysis — one schedule entry per profile.

Config file format (version 2):

    {
      "version": 2,
      "entries": {
        "youtube":   {"enabled": true, "hour": 7, "minute": 0, "timezone": "CET", "config": {...}},
        "inference": {"enabled": false, ...}
      }
    }

Old single-entry configs (pre-profiles) are migrated automatically on load:
the original file is backed up to <file>.bak and wrapped as the "youtube" entry.
"""
import asyncio
import json
import shutil
import threading
from datetime import datetime, timedelta
from pathlib import Path
import zoneinfo
from typing import Dict

from config import SCHEDULE_CONFIG_FILE


class SimpleScheduler:
    """Daily scheduler running in a background thread, one entry per profile.

    Firing is based on a per-entry "next due" datetime rather than an exact
    hh:mm match, so a long-running report can't make a second profile
    scheduled in the same (or the next) minute miss its slot.
    """

    def __init__(self, config_file: str = SCHEDULE_CONFIG_FILE):
        self.config_file = Path(config_file)
        self.entries: Dict[str, dict] = {}
        self._next_due: Dict[str, datetime] = {}
        self.loop = None
        self.thread = None
        self.stop_event = threading.Event()

        # ✅ Ensure config directory exists and file path is correct
        self._ensure_config_file()

    def _ensure_config_file(self):
        """Ensure the config file exists and is not a directory."""
        try:
            # Create parent directory if it doesn't exist
            self.config_file.parent.mkdir(parents=True, exist_ok=True)

            # If path exists as directory, remove it
            if self.config_file.exists() and self.config_file.is_dir():
                print(f"⚠️ Removing directory at config path: {self.config_file}")
                shutil.rmtree(self.config_file)

            # Create empty config file if it doesn't exist
            if not self.config_file.exists():
                with open(self.config_file, 'w') as f:
                    json.dump({"version": 2, "entries": {}}, f, indent=2)
                print(f"✅ Created schedule config file: {self.config_file}")

        except Exception as e:
            print(f"❌ Failed to ensure config file: {e}")

    def _migrate_v1(self, data: dict) -> dict:
        """Wrap an old single-entry config as the 'youtube' entry (v2 format)."""
        print("🔁 Migrating schedule config to multi-profile format (v2)...")
        backup = self.config_file.with_suffix(self.config_file.suffix + ".bak")
        try:
            shutil.copy2(self.config_file, backup)
            print(f"💾 Old config backed up to: {backup}")
        except Exception as e:
            print(f"⚠️ Could not back up old config: {e}")

        migrated = {"version": 2, "entries": {"youtube": data}}
        with open(self.config_file, 'w') as f:
            json.dump(migrated, f, indent=2)
        print(
            "✅ Migrated old schedule as the 'youtube' entry — re-save it from the "
            "UI to adopt the current profile prompt"
        )
        return migrated

    def load_config(self) -> dict:
        """Load schedule configuration from file (migrating old formats)."""
        try:
            if self.config_file.exists() and self.config_file.is_file():
                with open(self.config_file, 'r') as f:
                    data = json.load(f)

                if "entries" not in data and ("enabled" in data or "hour" in data):
                    data = self._migrate_v1(data)

                self.entries = data.get("entries", {})
                self._next_due.clear()
                for slug, entry in self.entries.items():
                    print(
                        f"✅ Loaded schedule '{slug}': "
                        f"{int(entry.get('hour', 9)):02d}:{int(entry.get('minute', 0)):02d} "
                        f"{entry.get('timezone', 'Etc/UTC')} (enabled: {entry.get('enabled', False)})"
                    )
                return data
            else:
                print(f"⚠️ Config file not found or is directory: {self.config_file}")
                self._ensure_config_file()  # Try to fix it
        except Exception as e:
            print(f"⚠️ Failed to load schedule config: {e}")
        return {}

    def _write(self) -> None:
        with open(self.config_file, 'w') as f:
            json.dump({"version": 2, "entries": self.entries}, f, indent=2)

    def save_entry(self, profile_slug: str, enabled: bool, hour: int, minute: int,
                   timezone: str, config: dict) -> bool:
        """Save (or update) one profile's schedule entry."""
        try:
            self._ensure_config_file()
            self.entries[profile_slug] = {
                "enabled": enabled,
                "hour": hour,
                "minute": minute,
                "timezone": timezone,
                "config": config,
            }
            self._next_due.pop(profile_slug, None)
            self._write()
            print(
                f"💾 Saved schedule '{profile_slug}': {hour:02d}:{minute:02d} "
                f"{timezone} (enabled: {enabled})"
            )
            return True
        except Exception as e:
            print(f"❌ Failed to save schedule config: {e}")
            import traceback
            traceback.print_exc()
            return False

    def disable_entry(self, profile_slug: str) -> bool:
        """Disable one profile's schedule entry (keeps its config)."""
        try:
            entry = self.entries.get(profile_slug)
            if not entry:
                print(f"ℹ️ No schedule entry for '{profile_slug}'")
                return True
            entry["enabled"] = False
            self._next_due.pop(profile_slug, None)
            self._write()
            print(f"💾 Disabled schedule '{profile_slug}'")
            return True
        except Exception as e:
            print(f"❌ Failed to disable schedule: {e}")
            return False

    @property
    def any_enabled(self) -> bool:
        return any(e.get("enabled") for e in self.entries.values())

    async def run_analysis(self, profile_slug: str, entry: dict):
        """Run the analysis workflow for one profile's saved configuration."""
        print(f"🚀 Starting scheduled analysis for '{profile_slug}' at {datetime.now()}")
        config = entry.get("config", {})

        try:
            from workflow import run_complete_workflow
            from utils import parse_subreddit_config

            # Parse comma-separated string fields
            def _csv(key):
                return [v.strip() for v in str(config.get(key, '') or '').split(",") if v.strip()]

            # Empty subreddit config is fine — the profile may be GitHub/HN/arXiv-only
            subreddit_dict = parse_subreddit_config(config.get('subreddit_config', '') or '')

            sender_list = _csv('allowed_senders') if config.get('fetch_emails') else None

            # Run workflow (TTS/podcast is decoupled — scheduled runs produce the report only)
            await run_complete_workflow(
                subreddit_config=subreddit_dict,
                time_filter=config.get('time_filter', 'day'),
                top_comments=int(config.get('top_comments', 10)),
                replies_per_comment=int(config.get('replies_per_comment', 5)),
                model=config.get('model', 'gemini-2.5-pro'),
                system_prompt=config.get('system_prompt', ''),
                user_prompt=config.get('user_prompt', ''),
                profile_slug=profile_slug,
                fetch_twitter=config.get('fetch_twitter', False),
                twitter_handles=_csv('twitter_handles'),
                twitter_queries=_csv('twitter_queries'),
                twitter_max_tweets=int(config.get('twitter_max_tweets', 20)),
                twitter_hours_back=int(config.get('twitter_hours_back', 24)),
                fetch_emails=config.get('fetch_emails', False),
                email_address=config.get('email_address'),
                email_password=config.get('email_password'),
                allowed_senders=sender_list,
                email_hours_back=int(config.get('email_hours_back', 24)),
                max_emails=int(config.get('max_emails', 20)),
                fetch_github=config.get('fetch_github', False),
                github_repos=_csv('github_repos'),
                github_hours_back=int(config.get('github_hours_back', 48)),
                fetch_hackernews=config.get('fetch_hackernews', False),
                hackernews_queries=_csv('hackernews_queries'),
                hackernews_hours_back=int(config.get('hackernews_hours_back', 24)),
                hackernews_min_points=int(config.get('hackernews_min_points', 10)),
                fetch_arxiv=config.get('fetch_arxiv', False),
                arxiv_queries=_csv('arxiv_queries'),
                arxiv_categories=_csv('arxiv_categories'),
                arxiv_hours_back=int(config.get('arxiv_hours_back', 48)),
                send_to_telegram=True  # Always send to Telegram for scheduled runs
            )

            print(f"✅ Scheduled analysis completed for '{profile_slug}'")

        except Exception as e:
            print(f"❌ Error in scheduled analysis for '{profile_slug}': {e}")
            import traceback
            traceback.print_exc()

            try:
                from telegram_sender import send_error_notification
                await send_error_notification(f"[{profile_slug}] {e}")
            except:
                pass

    @staticmethod
    def _compute_next_due(entry: dict, now: datetime) -> datetime:
        """Next scheduled datetime strictly after `now` (in the entry's tz)."""
        due = now.replace(
            hour=int(entry.get("hour", 9)),
            minute=int(entry.get("minute", 0)),
            second=0,
            microsecond=0,
        )
        if due <= now:
            due += timedelta(days=1)
        return due

    def _entry_now(self, entry: dict) -> datetime:
        try:
            tz = zoneinfo.ZoneInfo(entry.get("timezone", "Etc/UTC"))
        except Exception:
            tz = zoneinfo.ZoneInfo("Etc/UTC")
        return datetime.now(tz)

    async def scheduler_loop(self):
        """Main scheduler loop that checks all entries every minute."""
        print("⏰ Scheduler started (checking every 60s)")

        while not self.stop_event.is_set():
            try:
                # Collect everything that is due BEFORE running anything, so a
                # long run can't make a same-minute entry miss its slot.
                due_now = []
                for slug, entry in list(self.entries.items()):
                    if not entry.get("enabled"):
                        self._next_due.pop(slug, None)
                        continue

                    now = self._entry_now(entry)
                    due = self._next_due.get(slug)
                    if due is None:
                        self._next_due[slug] = self._compute_next_due(entry, now)
                        continue

                    if now >= due:
                        self._next_due[slug] = self._compute_next_due(entry, now)
                        due_now.append((slug, entry))

                for slug, entry in due_now:
                    print(f"⏰ Scheduled time reached for '{slug}': {self._entry_now(entry)}")
                    await self.run_analysis(slug, entry)

                # Wait 60 seconds before next check
                await asyncio.sleep(60)

            except Exception as e:
                print(f"❌ Scheduler error: {e}")
                await asyncio.sleep(60)

    def start(self):
        """Start the scheduler in a background thread."""
        if self.thread and self.thread.is_alive():
            print("⚠️ Scheduler already running")
            return

        self.stop_event.clear()

        def run_scheduler():
            # Create new event loop for this thread
            self.loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self.loop)

            try:
                self.loop.run_until_complete(self.scheduler_loop())
            except Exception as e:
                print(f"❌ Scheduler thread error: {e}")
            finally:
                self.loop.close()

        self.thread = threading.Thread(target=run_scheduler, daemon=True)
        self.thread.start()
        print("✅ Scheduler thread started")

    def stop(self):
        """Stop the scheduler."""
        if self.thread and self.thread.is_alive():
            print("🛑 Stopping scheduler...")
            self.stop_event.set()
            if self.loop:
                self.loop.call_soon_threadsafe(self.loop.stop)
            self.thread.join(timeout=5)
            print("✅ Scheduler stopped")

    def restart(self):
        """Restart the scheduler with new configuration."""
        self.stop()
        self.start()

    def get_status(self) -> dict:
        """Get current scheduler status (one block per profile entry)."""
        is_running = bool(self.thread and self.thread.is_alive())

        entries_status = {}
        for slug, entry in self.entries.items():
            info = {
                "enabled": bool(entry.get("enabled")),
                "scheduled_time": f"{int(entry.get('hour', 9)):02d}:{int(entry.get('minute', 0)):02d}",
                "timezone": entry.get("timezone", "Etc/UTC"),
            }
            if info["enabled"] and is_running:
                now = self._entry_now(entry)
                next_run = self._compute_next_due(entry, now)
                info["next_run"] = next_run.strftime("%Y-%m-%d %H:%M:%S %Z")
            entries_status[slug] = info

        return {"running": is_running, "entries": entries_status}


# Global scheduler instance
scheduler = SimpleScheduler()


def initialize_scheduler():
    """Initialize scheduler on app startup."""
    print("🔧 Initializing scheduler...")

    # Load saved configuration
    scheduler.load_config()

    # Start scheduler if any profile entry is enabled
    enabled_slugs = [slug for slug, e in scheduler.entries.items() if e.get("enabled")]
    if enabled_slugs:
        scheduler.start()
        print(f"✅ Scheduler started for: {', '.join(enabled_slugs)}")
    else:
        print("ℹ️ Scheduler disabled (enable in UI)")
