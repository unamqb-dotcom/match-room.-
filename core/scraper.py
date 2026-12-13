import requests
from bs4 import BeautifulSoup
from datetime import datetime, date
import re
import json
from pathlib import Path

CONFIG = json.loads(Path("config/settings.json").read_text())

def fetch_today_fixtures() -> list[dict]:
    url = CONFIG["league_url"] + CONFIG["season_path"]
    
    # Use a realistic browser User-Agent so the site doesn't block us
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.5"
    }
    
    resp = requests.get(url, headers=headers, timeout=30)
    resp.raise_for_status()

    soup = BeautifulSoup(resp.text, "html.parser")
    
    # Try to find a table, or any row (tr) element
    table = soup.find("table")
    if not table:
        # If no table is found, print a snippet of the HTML to debug, then raise error
        print(f"DEBUG: Failed to find table. Page title: {soup.title.string if soup.title else 'No Title'}")
        print(f"DEBUG: HTML Snippet: {resp.text[:500]}")
        raise RuntimeError("Match hub table not found. The URL might be wrong, or the site uses JavaScript.")

    today = date.today()
    fixtures = []

    for row in table.find_all("tr")[1:]:  # skip header
        cols = [c.get_text(strip=True) for c in row.find_all("td")]
        if len(cols) < 3:
            continue

        raw_date, raw_time, home, away = cols[0], cols[1], cols[2], cols[3] if len(cols) > 3 else ("", "")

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
    return name.strip()
