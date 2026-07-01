"""
Decoupled podcast generation.

The report workflow (workflow.py) no longer produces audio. Instead, a podcast
is generated on demand from any existing report: pick a run, read its report,
and synthesize audio.wav next to it using the Gemini TTS service.

Runs may live in the new date-organized layout
(outputs/<YYYY-MM>/week-<n>/run_.../report.md) or the legacy flat layout
(outputs/run_.../analysis.txt). Both are supported.
"""
from pathlib import Path
from typing import List, Optional

from config import OUTPUTS_DIR
from tts_service import TTSInference
from telegram_sender import send_telegram_audio

_REPORT_NAMES = ("report.md", "analysis.txt")  # new, then legacy


def _report_file(run_folder: Path) -> Optional[Path]:
    """Return the report file in a run folder (new report.md or legacy analysis.txt)."""
    for name in _REPORT_NAMES:
        p = run_folder / name
        if p.is_file():
            return p
    return None


def list_report_runs() -> List[str]:
    """
    Return run folders that contain a report, newest first, as paths relative to
    outputs/ (e.g. "2026-06/week-4/run_...", or legacy "run_..."). Covers both
    the new nested layout (report.md) and legacy flat layout (analysis.txt).
    """
    outputs = Path(OUTPUTS_DIR)
    if not outputs.exists():
        return []

    folders = set()
    for rep in outputs.rglob("report.md"):
        folders.add(rep.parent)
    for an in outputs.rglob("analysis.txt"):
        if not (an.parent / "report.md").exists():
            folders.add(an.parent)

    rels = [p.relative_to(outputs).as_posix() for p in folders]
    # Folder basenames are run_YYYY-MM-DD_HH-MM-SS, so sorting by basename = by time
    rels.sort(key=lambda r: r.rsplit("/", 1)[-1], reverse=True)
    return rels


def _read_report_text(run_folder: Path) -> str:
    """
    Read the report and return just the body for narration.

    Reports have a metadata header followed by a "---\\n\\n" separator and then
    the analysis. Narrate only the body when that marker is present.
    """
    report_file = _report_file(run_folder)
    if report_file is None:
        raise FileNotFoundError(f"No report found in {run_folder}")
    text = report_file.read_text(encoding="utf-8")
    marker = "---\n\n"
    if marker in text:
        return text.split(marker, 1)[1].strip()
    return text.strip()


async def generate_podcast_from_report(
    run_name: str,
    tts_model: str = "gemini-2.5-flash-preview-tts",
    voice_name: str = "Sadaltager",
    tone_instructions: Optional[str] = None,
    send_to_telegram: bool = False,
) -> str:
    """
    Generate audio.wav from an existing report folder.

    Args:
        run_name: Run folder path relative to outputs/ (from list_report_runs()).
        tts_model: Gemini TTS model.
        voice_name: Voice to use.
        tone_instructions: Optional tone/style instructions.
        send_to_telegram: Whether to push the resulting audio to Telegram.

    Returns:
        Path to the generated audio file.
    """
    run_folder = Path(OUTPUTS_DIR) / run_name
    if _report_file(run_folder) is None:
        raise FileNotFoundError(f"No report found in {run_folder}")

    report_text = _read_report_text(run_folder)
    if not report_text:
        raise ValueError(f"Report in {run_name} is empty")

    print(f"🎙️ Generating podcast from {run_name}...")
    tts = TTSInference()
    audio_file = await tts.generate_audio(
        text=report_text,
        voice_name=voice_name,
        tone_instructions=tone_instructions,
        model=tts_model,
        output_folder=str(run_folder),
    )

    if send_to_telegram:
        await send_telegram_audio(audio_file, caption=f"🎙️ Podcast: {run_name}")

    print(f"✅ Podcast saved: {audio_file}")
    return audio_file
