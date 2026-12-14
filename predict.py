"""Reads the pasted league page, remembers results and estimates draw risk. council.py makes the picks."""
import csv
import re
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

# Settings
PICKS_PER_DAY = 10
MAX_PER_PLAYER = 3
MAX_DRAW_RISK = 0.14    # only used to measure the track record
MIN_GAMES = 10          # per player, before a match can be picked
FRESH_DAYS = 3          # each player needs a result this recent
MIN_GAP_MINUTES = 30    # between kickoffs
NOTICE_MINUTES = 15     # ignore matches starting sooner than this
ALARM_MINUTES = 10
ODDS = 1.13             # usual Betway odds for "home or away"
MIN_GRADED = 200        # past games needed to judge the estimate

SITE_TZ = ZoneInfo("Europe/Belgrade")      # times on the league site
MY_TZ = ZoneInfo("Africa/Johannesburg")

PASTE = Path("paste.txt")
HISTORY = Path("data/history.csv")
REPORT = Path("reports/latest.md")
FIELDS = ["date", "time", "home", "away", "home_goals", "away_goals"]

TEAM = r"[A-ZÀ-ÖØ-Þ][^\n():,]{0,35}?\s*\([^\W_]+\)"   # skips sentences in the match recap
TOKEN = re.compile(
    r"(?P<date>\b\d{2}\.\d{2}\.\d{4}\b)"
    rf"|(?P<match>(?P<home>{TEAM})\s+(?:(?P<hg>\d{{1,2}})\s*[-–]\s*(?P<ag>\d{{1,2}})|(?P<vs>[Vv][Ss]?))\s+(?P<away>{TEAM}))"
    r"|(?P<time>\b(?:[01]?\d|2[0-3]):[0-5]\d\b)"
)


def parse(text):
    """Return (results, fixtures) from anything pasted: single lines or a whole copied page."""
    text = re.sub(r"\(\s*HT[^)]*\)", " ", text, flags=re.I)
    text = re.sub(r"\b(HOME|AWAY) TEAM\b", "\n", text)
    results, fixtures, date, time = [], [], "", ""
    for m in TOKEN.finditer(text):
        if m["date"]:
            date = datetime.strptime(m["date"], "%d.%m.%Y").date().isoformat()
            time = ""
        elif m["time"]:
            time = m["time"].zfill(5)
        else:
            row = {"date": date, "time": time,
                   "home": " ".join(m["home"].split()), "away": " ".join(m["away"].split())}
            if m["vs"]:
                fixtures.append(row)
            else:
                results.append({**row, "home_goals": int(m["hg"]), "away_goals": int(m["ag"])})
    return results, fixtures


def player(team):
    return team[team.rfind("(") + 1:-1].lower()


def load_history():
    if not HISTORY.exists():
        return []
    with HISTORY.open(newline="", encoding="utf-8") as f:
        return [{**r, "home_goals": int(r["home_goals"]), "away_goals": int(r["away_goals"])}
                for r in csv.DictReader(f)]


def add_results(history, new, today):
    """Add results not seen before. Pasting the same page twice changes nothing."""
    def key(r):
        return (r["time"], r["home"].lower(), r["away"].lower(), r["home_goals"], r["away_goals"])

    seen = {}
    for r in history:
        seen.setdefault(key(r), []).append(r["date"])
    added = 0
    for r in new:
        dates = seen.get(key(r), [])
        if dates and (not r["date"] or r["date"] in dates):
            continue
        r = {**r, "date": r["date"] or today}
        history.append(r)
        seen.setdefault(key(r), []).append(r["date"])
        added += 1
    history.sort(key=lambda r: (r["date"], r["time"]))
    return added


def save_history(history):
    HISTORY.parent.mkdir(exist_ok=True)
    with HISTORY.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(history)


def draws(games):
    return sum(g["home_goals"] == g["away_goals"] for g in games)


def draw_risk(history, a, b, today):
    """Estimated chance of a draw, or None if there isn't enough recent data."""
    rates = []
    for p in (a, b):
        games = [g for g in history if p in (player(g["home"]), player(g["away"]))]
        if len(games) < MIN_GAMES:
            return None
        if (today - datetime.fromisoformat(games[-1]["date"]).date()).days > FRESH_DAYS:
            return None
        last = games[-20:]
        # pull small samples towards the usual 16% draw rate
        rates.append((draws(last) + 10 * 0.16) / (len(last) + 10))
    risk = sum(rates) / 2
    meetings = [g for g in history if {player(g["home"]), player(g["away"])} == {a, b}][-20:]
    return (draws(meetings) + 20 * risk) / (len(meetings) + 20)


def track_record(history):
    """How often games rated safe enough really drew, using only what was known before each one."""
    past, batch, graded, drawn = [], [], 0, 0
    for i, m in enumerate(history):
        batch.append(m)
        following = history[i + 1] if i + 1 < len(history) else None
        if following and (following["date"], following["time"]) == (m["date"], m["time"]):
            continue
        day = datetime.fromisoformat(m["date"]).date()
        for g in batch:
            risk = draw_risk(past, player(g["home"]), player(g["away"]), day)
            if risk is not None and risk < MAX_DRAW_RISK:
                graded += 1
                drawn += g["home_goals"] == g["away_goals"]
        past += batch
        batch = []
    return graded, drawn


def doubt(history):
    """A reason to give no picks, or "" if the past record is good enough."""
    graded, drawn = track_record(history)
    if graded < MIN_GRADED:
        return f"Only {graded} past games to judge the estimate by; {MIN_GRADED} are needed."
    if drawn / graded >= 1 - 1 / ODDS:
        return (f"In {graded} past games rated safe enough, {drawn / graded:.1%} still drew. "
                f"At odds of {ODDS} it must be under {1 - 1 / ODDS:.1%} to break even.")
    return ""


def candidates(history, fixtures, now):
    today = now.astimezone(MY_TZ).date()
    found = {}
    for f in fixtures:
        if not f["time"]:
            continue
        day = datetime.fromisoformat(f["date"]).date() if f["date"] else today
        kickoff = datetime.combine(day, datetime.strptime(f["time"], "%H:%M").time(), SITE_TZ).astimezone(MY_TZ)
        if kickoff.date() != today or kickoff < now + timedelta(minutes=NOTICE_MINUTES):
            continue
        risk = draw_risk(history, player(f["home"]), player(f["away"]), today)
        if risk is not None:
            found[(kickoff, f["home"], f["away"])] = {**f, "kickoff": kickoff, "risk": risk}
    return sorted(found.values(), key=lambda c: c["kickoff"])
