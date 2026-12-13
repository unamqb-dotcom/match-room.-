import json
from pathlib import Path
from datetime import date
from collections import defaultdict

PRED_DIR = Path("predictions")
REPORT_DIR = Path("reports")
REPORT_DIR.mkdir(exist_ok=True)
today = date.today().isoformat()

all_preds = []
for f in PRED_DIR.glob(f"{today}_*.json"):
    all_preds.extend(json.loads(f.read_text()))

# Group by match to highlight disagreements
by_match = defaultdict(list)
for p in all_preds:
    by_match[p["match_id"]].append(p)

lines = [f"# KidHub Daily Report – {today}", ""]
disagreements = 0
for match_id, preds in by_match.items():
    first = preds[0]
    lines.append(f"## {first['home']} vs {first['away']}")
    lines.append(f"**Kickoff (CET):** {first['kickoff_cet']}")
    lines.append("")
    picks = set()
    for p in preds:
        picks.add(p["double_chance"])
        lines.append(f"- **Agent {p['agent']}:** {p['double_chance']} win (confidence {p['confidence']}) – {p['reason']}")
        lines.append(f"  - *Gemini:* `{p['gemini_alarm']}`")
    if len(picks) > 1:
        disagreements += 1
        lines.append("  ⚠️ **Agents disagree on this match.**")
    lines.append("")

lines.insert(1, f"**Total matches analysed:** {len(by_match)}  ")
lines.insert(2, f"**Matches with disagreement:** {disagreements}")
lines.append("---")
lines.append("### Final Consensus Picks (Majority Vote)")
for match_id, preds in by_match.items():
    votes = defaultdict(int)
    for p in preds:
        votes[p["double_chance"]] += 1
    winner = max(votes, key=votes.get)
    first = preds[0]
    lines.append(f"- **{first['home']} vs {first['away']}:** {winner} (votes: {dict(votes)})")

report_path = REPORT_DIR / f"{today}.md"
report_path.write_text("\n".join(lines))
print(f"Report written to {report_path}")
