from datetime import datetime, timedelta
import pytz
import json
from pathlib import Path

CONFIG = json.loads(Path("config/settings.json").read_text())

def build_gemini_alarm(home: str, away: str, kickoff_cet_iso: str) -> str:
    """
    Converts a CET kickoff to SAST and returns a single Gemini voice‑command string.
    Gemini accepts: 'Set an alarm for [time] on [day] for [event]'.
    """
    cet = pytz.timezone(CONFIG["source_timezone"])
    sast = pytz.timezone(CONFIG["target_timezone"])

    kickoff_cet = datetime.fromisoformat(kickoff_cet_iso)
    if kickoff_cet.tzinfo is None:
        kickoff_cet = cet.localize(kickoff_cet)

    kickoff_sast = kickoff_cet.astimezone(sast)
    alarm_sast = kickoff_sast - timedelta(minutes=CONFIG["alarm_offset_minutes"])

    time_str = alarm_sast.strftime("%H:%M")
    day_str = alarm_sast.strftime("%d %B %Y")

    return f'Set an alarm for {time_str} on {day_str} for {home} vs {away}.'
