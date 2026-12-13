import json
import sys
from pathlib import Path
from datetime import date

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.scraper import fetch_today_fixtures
from core.features import TeamHistory, build_match_features
from core.predictor import double_chance_pick
from core.alarm_builder import build_gemini_alarm

AGENT_NAME = "Alpha"
OUTPUT_DIR = Path("predictions")
REPORT_DIR = Path("reports")
OUTPUT_DIR.mkdir(exist_ok=True)
REPORT_DIR.mkdir(exist_ok=True)

def run():
    fixtures = fetch_today_fixtures()
    if not fixtures:
        print(f"[{AGENT_NAME}] No fixtures found for today.")
        return []

    # In production you would seed TeamHistory from a persisted store (e.g., previous days' results).
    # For a working starting point, we initialise an empty history. The scraper can be extended
    # to also fetch the "Results" tab and populate this.
    history = TeamHistory()

    predictions = []
    for fx in fixtures[:20]:  # cap at 20 per agent; if fewer than 20 exist, use all
        feats = build_match_features(fx, history)
        pick = double_chance_pick(feats)

        alarm = build_gemini_alarm(fx["home"], fx["away"], fx["kickoff_cet"])
        predictions.append({
            "agent": AGENT_NAME,
            "match_id": fx["match_id"],
            "home": fx["home"],
            "away": fx["away"],
            "kickoff_cet": fx["kickoff_cet"],
            "double_chance": pick["pick"],
            "confidence": pick["confidence"],
            "reason": pick["reason"],
            "gemini_alarm": alarm,
        })

    out_path = OUTPUT_DIR / f"{date.today().isoformat()}_{AGENT_NAME}.json"
    out_path.write_text(json.dumps(predictions, indent=2))
    print(f"[{AGENT_NAME}] Wrote {len(predictions)} predictions to {out_path}")
    return predictions

if __name__ == "__main__":
    run()
