import json
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

CONFIG = json.loads(Path("config/settings.json").read_text())

TIME_RE = re.compile(r"\b([01]\d|2[0-3]):[0-5]\d\b")


def fetch_today_fixtures() -> list[dict]:
    url = CONFIG["league_url"] + CONFIG["season_path"]

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()

        print(f"Navigating to {url}...")
        response = page.goto(url, wait_until="domcontentloaded", timeout=60000)
        print(f"Status code: {response.status if response else 'none'}")

        try:
            page.wait_for_selector(".match-hub-carousel-container, .matches", timeout=20000)
            print("Match container found!")
        except Exception as e:
            print(f"Warning: Match container not found within 20s. Error: {e}")

        html_content = page.content()
        Path("debug_page.html").write_text(html_content, encoding="utf-8")
        browser.close()

    soup = BeautifulSoup(html_content, "html.parser")
    fixtures = parse_fixtures(soup)
    print(f"Extracted {len(fixtures)} matches for today.")

    if not fixtures:
        title = soup.title.get_text(strip=True) if soup.title else "no title"
        classes = sorted({c for tag in soup.find_all(class_=True) for c in tag["class"]
                          if re.search("match|fixture", c, re.I)})
        print("----- DEBUG: screenshot everything below -----")
        print(f"Page title: {title}")
        print(f"Match-like classes: {classes[:30]}")
        print(f"Page text: {soup.get_text(' ', strip=True)[:1500]}")
        print("----- END DEBUG -----")

    return fixtures


def parse_fixtures(soup) -> list[dict]:
    today = datetime.now(ZoneInfo(CONFIG["source_timezone"])).date()
    fixtures = {}

    for match in soup.find_all(class_=re.compile(r"match|fixture", re.I)):
        text = match.get_text(separator=" ", strip=True)

        times = list(TIME_RE.finditer(text))
        if len(times) != 1:
            continue

        rest = re.sub(r"\(HT.*?\)", "", text[times[0].end():])
        parts = re.split(r"\s+VS\s+|\s+\d+\s*-\s*\d+\s+", rest, flags=re.I)
        if len(parts) != 2:
            continue

        home, away = parts[0].strip(), parts[1].strip()
        if not home or not away:
            continue

        kickoff = datetime.combine(today, datetime.strptime(times[0].group(0), "%H:%M").time())
        match_id = f"{home}_{away}_{kickoff.isoformat()}"
        fixtures[match_id] = {
            "match_id": match_id,
            "home": home,
            "away": away,
            "kickoff_cet": kickoff.isoformat(),
            "raw": text,
        }

    return list(fixtures.values())
