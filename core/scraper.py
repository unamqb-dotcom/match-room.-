import json
from datetime import datetime, date
import re
from pathlib import Path
from bs4 import BeautifulSoup

from playwright.sync_api import sync_playwright

CONFIG = json.loads(Path("config/settings.json").read_text())

def fetch_today_fixtures() -> list[dict]:
    url = CONFIG["league_url"] + CONFIG["season_path"]
    fixtures = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        
        print(f"Navigating to {url}...")
        page.goto(url, wait_until="networkidle", timeout=60000)
        
        # DEBUG: Save the page HTML to a file so we can inspect it if it fails
        html_content = page.content()
        Path("debug_page.html").write_text(html_content, encoding="utf-8")
        print("Saved page HTML to debug_page.html for inspection.")

        # Try to wait for a table, but don't crash immediately if it's not there
        try:
            page.wait_for_selector("table", timeout=15000)
            print("Table found!")
        except Exception as e:
            print(f"Warning: Table not found within 15s. Error: {e}")
            # We will still try to parse whatever HTML we have

        html_content = page.content()
        browser.close()

    soup = BeautifulSoup(html_content, "html.parser")
    
    # Try to find a table
    table = soup.find("table")
    
    # Fallback: If no table, try to find rows directly (some sites use divs)
    if not table:
        print("No <table> tag found. Trying to find match rows using alternative tags...")
        # Look for divs that might contain match info (adjust based on debug_page.html)
        rows = soup.find_all("div", class_=re.compile("match|fixture|row", re.I))
        if rows:
            print(f"Found {len(rows)} potential match rows using <div> fallback.")
            # You will need to adapt the parsing logic below based on the actual HTML structure
            # For now, we raise an error to prompt inspection
            raise RuntimeError("Table not found, but divs found. Please check debug_page.html to update the parser.")
        else:
            raise RuntimeError("No match data found. Check debug_page.html to see what the page looks like.")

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
