"""Five free AIs each pick matches, read each other's reasons, then vote."""
import csv
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

import predict as p

SHORTLIST = 40   # matches the AIs choose from
RANKED = 15      # how many each AI ranks
PICKS = Path("data/picks.csv")   # what was picked, so it can be checked against results
PICK_FIELDS = ["date", "time", "home", "away", "source"]

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:generateContent"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
MISTRAL_URL = "https://api.mistral.ai/v1/chat/completions"
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

RULES = f"""You are one of several advisers on eSoccer (FIFA) matches. The bet is "home or away": it loses only if the match is a draw.
Choose the matches least likely to draw. Rank up to {RANKED}, best first. Use only the data given; do not invent facts.
The final list allows each player (name in brackets) at most {p.MAX_PER_PLAYER} times and kickoffs at least {p.MIN_GAP_MINUTES} minutes apart, so spread your choices over different players and times.
Say honestly what you doubt, including if none of the matches looks good.
Reply with JSON only: {{"comment": "your view in under 80 words, plain English", "picks": [{{"id": 1, "why": "under 15 words"}}]}}"""


def post(url, headers, body, timeout=90):
    request = urllib.request.Request(url, json.dumps(body).encode(), {
        "Content-Type": "application/json", "User-Agent": "match-room-predictor", **headers})
    for attempt in (1, 2, 3):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.load(response)
        except (TimeoutError, urllib.error.URLError) as error:   # slow or dropped connection
            if attempt == 2:
                raise RuntimeError(f"connection problem: {error}")
            time.sleep(10)
        except urllib.error.HTTPError as error:
            # free plans limit requests per minute, and busy servers answer 5xx
            if attempt == 3 or (error.code != 429 and error.code < 500):
                raise RuntimeError(f"error {error.code}: {error.read().decode(errors='replace')[:200]}")
            time.sleep(65)


def first_working(attempts):
    """Try each way of asking in turn; the next one is used when one fails."""
    errors = []
    for ask in attempts:
        try:
            return ask()
        except Exception as error:
            errors.append(str(error))
    raise RuntimeError(" | ".join(errors))


def gemini_ask(model, prompt, key, thinking):
    config = {"responseMimeType": "application/json"}
    if thinking:   # Gemini 3.8 thinks at "medium" by default, which can be too slow
        config["thinkingConfig"] = {"thinkingLevel": thinking}
    data = post(GEMINI_URL.replace("gemini-3.8-flash", model), {"x-goog-api-key": key}, {
        "contents": [{"parts": [{"text": prompt}]}], "generationConfig": config})
    parts = data["candidates"][0]["content"]["parts"]
    return "".join(x.get("text", "") for x in parts if not x.get("thought"))


def gemini(prompt, key):
    return first_working([
        lambda: gemini_ask("gemini-3.8-flash", prompt, key, "low"),
        lambda: gemini_ask("gemini-3.8-flash", prompt, key, None),
        lambda: gemini_ask("gemini-3.6-flash", prompt, key, None),
        lambda: gemini_ask("gemini-3.5-flash-lite", prompt, key, None)])


def groq(model, prompt, key, tokens=3000, **extra):
    data = post(GROQ_URL, {"Authorization": f"Bearer {key}"}, {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "response_format": {"type": "json_object"},
        "reasoning_effort": "low",
        "max_completion_tokens": tokens, **extra})
    return data["choices"][0]["message"]["content"]


def gpt_oss(prompt, key):
    return first_working([lambda: groq("openai/gpt-oss-120b", prompt, key),
                          lambda: groq("openai/gpt-oss-20b", prompt, key)])


def qwen(prompt, key):
    return groq("qwen/qwen3.8-27b", prompt, key, tokens=900, reasoning_effort="none")   # its free plan allows 1000 output tokens a minute


def chat(url, model, prompt, key, **extra):
    data = post(url, {"Authorization": f"Bearer {key}"}, {
        "model": model, "messages": [{"role": "user", "content": prompt}], **extra})
    return data["choices"][0]["message"]["content"]


def mistral(prompt, key):
    return chat(MISTRAL_URL, "mistral-small-latest", prompt, key, response_format={"type": "json_object"})


def openrouter(prompt, key):
    return chat(OPENROUTER_URL, "openrouter/free", prompt, key)   # any free model it has available


AIS = [("Mistral", mistral, "MISTRAL_API_KEY"), ("OpenRouter", openrouter, "OPENROUTER_API_KEY"),
       ("Gemini", gemini, "GEMINI_API_KEY"), ("GPT-OSS", gpt_oss, "GROQ_API_KEY"), ("Qwen", qwen, "GROQ_API_KEY")]


def form(history, name):
    games = [g for g in history if name in (p.player(g["home"]), p.player(g["away"]))][-10:]
    won = drawn = scored = conceded = 0
    for g in games:
        mine, theirs = g["home_goals"], g["away_goals"]
        if p.player(g["away"]) == name:
            mine, theirs = theirs, mine
        won += mine > theirs
        drawn += mine == theirs
        scored += mine
        conceded += theirs
    return f"last{len(games)} W{won} D{drawn} L{len(games) - won - drawn} goals {scored}-{conceded}"


def describe(i, c, history):
    a, b = p.player(c["home"]), p.player(c["away"])
    meetings = [g for g in history if {p.player(g["home"]), p.player(g["away"])} == {a, b}][-20:]
    return (f"{i}. {c['kickoff']:%H:%M} {c['home']} vs {c['away']} | home: {form(history, a)} | "
            f"away: {form(history, b)} | head to head {p.draws(meetings)} draws in {len(meetings)} | "
            f"program's draw estimate {c['risk']:.0%}")


def read_answer(text, count):
    """Turn an AI's reply into (comment, [(id, why)]), ignoring ids that don't exist."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    data = json.loads(text[text.find("{"):text.rfind("}") + 1])
    picks, seen = [], set()
    for item in data.get("picks", []):
        try:
            i = int(item["id"])
        except (KeyError, TypeError, ValueError):
            continue
        if 1 <= i <= count and i not in seen:
            seen.add(i)
            picks.append((i, " ".join(str(item.get("why", "")).split())))
    return " ".join(str(data.get("comment", "")).split()), picks[:RANKED]


def discuss(matches, count):
    """Two rounds. Returns (final answers per AI, lines of discussion, problems)."""
    table = "\n".join(matches)
    first, last, talk, problems = {}, {}, [], []
    keys = {name: os.environ.get(env, "").strip() for name, _, env in AIS}
    for round_no in (1, 2):
        talk += ["", f"### Round {round_no}"]
        for name, ask, env in AIS:
            if not keys[name] or (round_no == 2 and name not in first):
                continue
            prompt = f"{RULES}\n\nYou are {name}.\n\nMatches:\n{table}"
            if round_no == 2:
                said = {who: f"{comment} Picks: " + "; ".join(f"{i} ({why})" if n < 5 else str(i) for n, (i, why) in enumerate(picks))
                        for who, (comment, picks) in first.items()}
                others = "\n".join(f"{who} said: {text}" for who, text in said.items() if who != name)
                prompt += (f"\n\nYour own first answer: {said[name]}\n\nThe other advisers:\n{others}\n\n"
                           "Say where you agree or disagree with the others, then give your final ranking.")
            try:
                answer = read_answer(ask(prompt, keys[name]), count)
            except Exception as error:   # one AI failing must not stop the report
                problems.append(f"{name} did not answer in round {round_no} ({error})".replace(keys[name], "***"))
                continue
            (first if round_no == 1 else last)[name] = answer
            talk += ["", f"**{name}:** {answer[0]}"]
    answered = {**first, **last}
    problems += [f"{name} is not connected yet (add the {env} secret)." for name, _, env in AIS if not keys[name]]
    return answered, talk, problems


def vote(shortlist, answers):
    """Matches more AIs chose come first, then higher ranks, then the program's estimate."""
    scored = []
    for i, c in enumerate(shortlist, 1):
        voters, points, reasons = [], 0, []
        for name, (_, picks) in answers.items():
            for rank, (pick, why) in enumerate(picks):
                if pick == i:
                    voters.append(name)
                    points += RANKED - rank
                    reasons.append(f"{name}: {why}")
        scored.append({**c, "voters": voters, "points": points, "reasons": reasons})
    scored.sort(key=lambda c: (-len(c["voters"]), -c["points"], c["risk"]))
    final, used = [], {}
    for c in scored:
        players = (p.player(c["home"]), p.player(c["away"]))
        too_close = any(abs((c["kickoff"] - f["kickoff"]).total_seconds()) < p.MIN_GAP_MINUTES * 60 for f in final)
        if len(final) == p.PICKS_PER_DAY or too_close or any(used.get(x, 0) >= p.MAX_PER_PLAYER for x in players):
            continue
        final.append(c)
        for x in players:
            used[x] = used.get(x, 0) + 1
    return sorted(final, key=lambda c: c["kickoff"])


def save_picks(final, shortlist, answers, now):
    """Save each source's picks. Once one of them has kicked off, later runs can't change that list."""
    rows = []
    if PICKS.exists():
        with PICKS.open(newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
    sources = {"Final vote": final, "Program alone": vote(shortlist, {})}
    sources.update({name: [shortlist[i - 1] for i, _ in picks[:p.PICKS_PER_DAY]]
                    for name, (_, picks) in answers.items()})
    today = now.astimezone(p.SITE_TZ).date().isoformat()
    clock = f"{now.astimezone(p.SITE_TZ):%H:%M}"
    for source, chosen in sources.items():
        mine = [r for r in rows if (r["date"], r["source"]) == (today, source)]
        if answers and chosen and all(r["time"] > clock for r in mine):
            rows = [r for r in rows if r not in mine]
            rows += [{"date": today, "time": f"{c['kickoff'].astimezone(p.SITE_TZ):%H:%M}",
                      "home": c["home"], "away": c["away"], "source": source} for c in chosen]
    PICKS.parent.mkdir(exist_ok=True)
    with PICKS.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=PICK_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    return rows


def scorecard(rows, history):
    """A pick is right if the match did not end in a draw."""
    results = {(g["date"], g["time"], g["home"].lower(), g["away"].lower()): g for g in history}
    tally = {}
    for r in rows:
        right, checked, waiting = tally.get(r["source"], (0, 0, 0))
        dates = [r["date"]]
        if r["time"] < "04:00":   # the league files after-midnight games under the day before
            dates.append((datetime.fromisoformat(r["date"]) - timedelta(days=1)).date().isoformat())
        game = next((results[k] for d in dates
                     if (k := (d, r["time"], r["home"].lower(), r["away"].lower())) in results), None)
        if game:
            right += game["home_goals"] != game["away_goals"]
            checked += 1
        else:
            waiting += 1
        tally[r["source"]] = (right, checked, waiting)
    lines = ["", "## Accuracy so far"]
    if not tally:
        return lines + ["", "Nothing recorded yet."]
    lines += ["", "| Who | Right | Checked | Accuracy | Waiting for results |", "|---|---|---|---|---|"]
    for source, (right, checked, waiting) in tally.items():
        rate = f"{right / checked:.1%}" if checked else "not yet"
        lines.append(f"| {source} | {right} | {checked} | {rate} | {waiting} |")
    usual = 1 - p.draws(history) / len(history)
    lines += ["", f"For comparison: any match at random avoids a draw {usual:.1%} of the time. "
                  f"Breaking even at odds {p.ODDS} needs {1 / p.ODDS:.1%}."]
    return lines


def report(final, talk, problems, warning, now, added, total, fixtures_read, scores):
    lines = [f"# Picks for {now.astimezone(p.MY_TZ):%A %d %B %Y}", ""]
    if warning:
        lines += [f"**Not safe.** {warning}", ""]
    if not final:
        lines += ["## No upcoming matches to pick from", "", "Paste a newer league page into paste.txt."]
    else:
        lines += ["Bet home or away (12), one at a time. Times are South African.", ""]
        for i, c in enumerate(final, 1):
            chosen = " + ".join(c["voters"]) or "program only, no AI chose it"
            lines.append(f"{i}. **{c['kickoff']:%H:%M}** {c['home']} vs {c['away']} "
                         f"(chosen by: {chosen}; estimated draw risk {c['risk']:.0%})")
            lines += [f"    - {r}" for r in c["reasons"]]
        lines += ["", "**Copy into Gemini:**", "", "```", f"Set {len(final)} alarms for today, with these labels:"]
        lines += [f"{c['kickoff'] - timedelta(minutes=p.ALARM_MINUTES):%H:%M} - {c['home']} vs {c['away']}, "
                  f"kickoff {c['kickoff']:%H:%M}" for c in final]
        lines += ["```", "", "Stop for the day if one draws."]
    lines += scores
    lines += ["", "## Discussion"]
    lines += talk if any(x.startswith("**") for x in talk) else ["", "No AI took part."]
    lines += [""] + [f"- {x}" for x in problems]
    lines += ["", "---", f"Last run {now.astimezone(p.MY_TZ):%H:%M}. New results saved: {added}. "
                         f"Total saved: {total}. Upcoming matches read: {fixtures_read}."]
    return "\n".join(lines) + "\n"


def main(now=None):
    now = now or datetime.now(p.MY_TZ)
    text = p.PASTE.read_text(encoding="utf-8") if p.PASTE.exists() else ""
    results, fixtures = p.parse(text)
    history = p.load_history()
    added = p.add_results(history, results, now.astimezone(p.SITE_TZ).date().isoformat())
    p.save_history(history)
    shortlist = sorted(p.candidates(history, fixtures, now), key=lambda c: c["risk"])[:SHORTLIST]
    shortlist.sort(key=lambda c: c["kickoff"])
    answers, talk, problems = {}, [], []
    if shortlist:
        matches = [describe(i, c, history) for i, c in enumerate(shortlist, 1)]
        answers, talk, problems = discuss(matches, len(shortlist))
    final = vote(shortlist, answers)
    connected = any(os.environ.get(env, "").strip() for _, _, env in AIS)
    failed = bool(shortlist and connected and not answers)
    scores = scorecard(save_picks(final, shortlist, answers, now), history)
    p.REPORT.parent.mkdir(exist_ok=True)
    text = report(final, talk, problems, p.doubt(history), now, added, len(history), len(fixtures), scores)
    if failed:
        text = text.replace("\n", "\n**ERROR: no AI answered, so these picks are the program's alone.**\n", 1)
    p.REPORT.write_text(text, encoding="utf-8")
    print(text)
    if failed:
        sys.exit(1)   # shows a red cross on GitHub


if __name__ == "__main__":
    main()
