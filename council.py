"""Gemini and GPT-OSS each pick matches, read each other's reasons, then vote."""
import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime

import predict as p

SHORTLIST = 25   # matches the AIs choose from
RANKED = 8       # how many each AI ranks

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:generateContent"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"

RULES = f"""You are one of several advisers on eSoccer (FIFA) matches. The bet is "home or away": it loses only if the match is a draw.
Choose the matches least likely to draw. Rank up to {RANKED}, best first. Use only the data given; do not invent facts.
Say honestly what you doubt, including if none of the matches looks good.
Reply with JSON only: {{"comment": "your view in under 80 words, plain English", "picks": [{{"id": 1, "why": "under 15 words"}}]}}"""


def post(url, headers, body):
    request = urllib.request.Request(url, json.dumps(body).encode(), {
        "Content-Type": "application/json", "User-Agent": "match-room-predictor", **headers})
    for attempt in (1, 2, 3):
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            # free plans limit requests per minute, and busy servers answer 5xx
            if attempt == 3 or (error.code != 429 and error.code < 500):
                raise RuntimeError(f"error {error.code}: {error.read().decode(errors='replace')[:200]}")
            time.sleep(65)


def gemini(prompt, key):
    data = post(GEMINI_URL, {"x-goog-api-key": key}, {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json"}})
    parts = data["candidates"][0]["content"]["parts"]
    return "".join(x.get("text", "") for x in parts if not x.get("thought"))


def gpt_oss(prompt, key):
    data = post(GROQ_URL, {"Authorization": f"Bearer {key}"}, {
        "model": "openai/gpt-oss-120b",
        "messages": [{"role": "user", "content": prompt}],
        "response_format": {"type": "json_object"},
        "reasoning_effort": "low",
        "max_completion_tokens": 2000})
    return data["choices"][0]["message"]["content"]


AIS = [("Gemini", gemini, "GEMINI_API_KEY"), ("GPT-OSS", gpt_oss, "GROQ_API_KEY")]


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
                others = "\n".join(
                    f"{other} said: {comment} Picks: " + "; ".join(f"{i} ({why})" for i, why in picks)
                    for other, (comment, picks) in first.items())
                prompt += f"\n\nFirst round:\n{others}\n\nSay where you agree or disagree, then give your final ranking."
            try:
                answer = read_answer(ask(prompt, keys[name]), count)
            except Exception as error:   # one AI failing must not stop the report
                problems.append(f"{name} did not answer in round {round_no} ({error})".replace(keys[name], "***"))
                continue
            (first if round_no == 1 else last)[name] = answer
            talk += ["", f"**{name}:** {answer[0]}"]
    problems += [f"{name} is not connected yet (add the {env} secret)." for name, _, env in AIS if not keys[name]]
    return {**first, **last}, talk, problems


def vote(shortlist, answers):
    """Matches both AIs chose come first, then higher ranks, then the program's estimate."""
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


def report(final, talk, problems, warning, now, added, total, fixtures_read):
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
        lines += [f"{c['kickoff'] - p.timedelta(minutes=p.ALARM_MINUTES):%H:%M} - {c['home']} vs {c['away']}, "
                  f"kickoff {c['kickoff']:%H:%M}" for c in final]
        lines += ["```", "", "Stop for the day if one draws."]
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
    p.REPORT.parent.mkdir(exist_ok=True)
    p.REPORT.write_text(report(final, talk, problems, p.doubt(history), now, added, len(history),
                               len(fixtures)), encoding="utf-8")
    print(p.REPORT.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
