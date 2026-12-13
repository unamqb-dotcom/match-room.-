import json
from datetime import datetime, date
import re
from pathlib import Path
from bs4 import BeautifulSoup

# Use Playwright instead of requests
from playwright.sync_api import sync_playwright

CONFIG = json.loads(Path("config/settings.json").read_text())

def fetch_today_fixtures() -> list[dict]:
    url = CONFIG["league_url"] + CONFIG["season_path"]
    fixtures = []

    with sync_playwright() as p:
        # Launch headless browser
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        
        print(f"Navigating to {url}...")
        page.goto(url, wait_until="networkidle", timeout=60000)
        
        # Wait for the WAF challenge to solve and the real content to load.
        # We wait for the <table> element to appear in the DOM.
        page.wait_for_selector("table", timeout=30000)
        
        html_content = page.content()
        browser.close()

    soup = BeautifulSoup(html_content, "html.parser")
    
    table = soup.find("table")
    if not table:
        print(f"DEBUG: HTML Snippet: {html_content[:500]}")
        raise RuntimeError("Match hub table not found even after browser render.")

    today = date.today()

    for row in table.find_all("tr")[1:]:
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
