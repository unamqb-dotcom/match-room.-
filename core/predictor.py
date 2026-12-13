import json
from pathlib import Path

CONFIG = json.loads(Path("config/settings.json").read_text())

def double_chance_pick(features: dict) -> dict:
    """
    Returns {'pick': 'HOME'|'AWAY', 'confidence': float, 'reason': str}.
    No draws allowed—if both sides look draw‑prone, the engine still forces
    a lean toward the side with the stronger signal, but lowers confidence.
    """
    home_strength = (
        features["home_form_wins"] * 2
        + features["home_avg_goals_for"] * 1.2
        - features["home_avg_goals_against"] * 0.8
        + features["h2h_a_wins"] * 0.5
        - features["home_matches_last_6h"] * 1.5
    )

    away_strength = (
        features["away_form_wins"] * 2
        + features["away_avg_goals_for"] * 1.2
        - features["away_avg_goals_against"] * 0.8
        + features["h2h_b_wins"] * 0.5
        - features["away_matches_last_6h"] * 1.5
    )

    # Draw penalty: if head‑to‑head shows many draws, reduce both sides equally
    draw_ratio = features["h2h_draws"] / max(features["h2h_matches"], 1)
    if draw_ratio > 0.4:
        home_strength *= 0.85
        away_strength *= 0.85

    if home_strength >= away_strength:
        pick = "HOME"
        margin = home_strength - away_strength
        confidence = min(0.90, 0.55 + margin * 0.08)
        reason = f"Home form ({features['home_form_wins']}W), H2H edge ({features['h2h_a_wins']} wins), fatigue differential."
    else:
        pick = "AWAY"
        margin = away_strength - home_strength
        confidence = min(0.90, 0.55 + margin * 0.08)
        reason = f"Away form ({features['away_form_wins']}W), H2H edge ({features['h2h_b_wins']} wins), fatigue differential."

    # If confidence is very low (close call), agents will disagree more often—this is intentional.
    return {
        "pick": pick,
        "confidence": round(confidence, 3),
        "reason": reason,
        "home_strength": round(home_strength, 2),
        "away_strength": round(away_strength, 2),
    }
