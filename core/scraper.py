import requests
from bs4 import BeautifulSoup
from datetime import datetime, date
import re
import json
from pathlib import Path

CONFIG = json.loads(Path("config/settings.json").read_text())

def fetch_today_fixtures() -> list[dict]:
    url = CONFIG["league_url"] + CONFIG["season_path"]
    headers = {"User-Agent": "Mozilla/5.0 (KidHub; +https://github.com/your-org/KidHub)"}
    resp = requests.get(url, headers=headers, timeout=30)
    resp.raise_for_status()

    soup = BeautifulSoup(resp.text, "html.parser")
    table = soup.find("table")  # LeagueRepublic renders the match hub as a table
    if not table:
        raise RuntimeError("Match hub table not found—page structure may have changed.")

    today = date.today()
    fixtures = []

    for row in table.find_all("tr")[1:]:  # skip header
        cols = [c.get_text(strip=True) for c in row.find_all("td")]
        if len(cols) < 3:
            continue

        raw_date, raw_time, home, away = cols[0], cols[1], cols[2], cols[3] if len(cols) > 3 else ("", "")

        # LeagueRepublic often combines date+time in the first column, or splits them.
        combined = f"{raw_date} {raw_time}".strip()
        match_dt = _parse_league_datetime(combined)
        if match_dt is None or match_dt.date() != today:
            continue

        fixtures.append({
            "match_id": f"{home}_{away}_{match_dt.isoformat()}",
            "home": _clean_team(home),
            "away": _clean_team(away),
            "kickoff_cet": match_dt.isoformat(),
            "raw": combined,
        })

    return fixtures

def _parse_league_datetime(s: str):
    """Handles DD/MM/YY HH:MM and DD/MM/YY formats seen on LeagueRepublic."""
    s = s.replace("|", " ").strip()
    patterns = [
        (r"(\d{2}/\d{2}/\d{2})\s+(\d{2}:\d{2})", "%d/%m/%y %H:%M"),
        (r"(\d{2}/\d{2}/\d{2})", "%d/%m/%y"),
    ]
    for pat, fmt in patterns:
        m = re.search(pat, s)
        if m:
            try:
                return datetime.strptime(m.group(0), fmt)
            except ValueError:
                continue
    return None

def _clean_team(name: str) -> str:
    # Remove club suffixes like "(Eadriatic esport)" if you only want the player name,
    # but keep them if you prefer full team identifiers.
    return name.strip()
