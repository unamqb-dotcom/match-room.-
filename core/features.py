import pandas as pd
from datetime import datetime, timedelta
from collections import defaultdict
import json
from pathlib import Path

CONFIG = json.loads(Path("config/settings.json").read_text())

class TeamHistory:
    def __init__(self):
        self.matches: list[dict] = []

    def add(self, home, away, home_score, away_score, dt):
        self.matches.append({
            "home": home, "away": away,
            "home_score": home_score, "away_score": away_score,
            "datetime": dt,
        })

    def head_to_head(self, team_a, team_b, window=10):
        h2h = [
            m for m in self.matches
            if {m["home"], m["away"]} == {team_a, team_b}
        ]
        h2h = sorted(h2h, key=lambda x: x["datetime"], reverse=True)[:window]
        if not h2h:
            return {"h2h_a_wins": 0, "h2h_b_wins": 0, "h2h_draws": 0, "h2h_matches": 0}

        a_wins = b_wins = draws = 0
        for m in h2h:
            if m["home_score"] == m["away_score"]:
                draws += 1
            elif (m["home"] == team_a and m["home_score"] > m["away_score"]) or \
                 (m["away"] == team_a and m["away_score"] > m["home_score"]):
                a_wins += 1
            else:
                b_wins += 1
        return {"h2h_a_wins": a_wins, "h2h_b_wins": b_wins, "h2h_draws": draws, "h2h_matches": len(h2h)}

    def recent_form(self, team, window=10):
        team_matches = [m for m in self.matches if m["home"] == team or m["away"] == team]
        team_matches = sorted(team_matches, key=lambda x: x["datetime"], reverse=True)[:window]
        if not team_matches:
            return {"form_wins": 0, "form_draws": 0, "form_losses": 0, "avg_goals_for": 0.0, "avg_goals_against": 0.0}

        wins = draws = losses = gf = ga = 0
        for m in team_matches:
            if m["home"] == team:
                scored, conceded = m["home_score"], m["away_score"]
            else:
                scored, conceded = m["away_score"], m["home_score"]

            gf += scored
            ga += conceded
            if scored > conceded:
                wins += 1
            elif scored == conceded:
                draws += 1
            else:
                losses += 1

        n = len(team_matches)
        return {
            "form_wins": wins, "form_draws": draws, "form_losses": losses,
            "avg_goals_for": round(gf / n, 2), "avg_goals_against": round(ga / n, 2),
        }

    def fatigue_score(self, team, lookback_hours=6):
        """Counts matches played in the last `lookback_hours` (proxy for fatigue)."""
        cutoff = datetime.now() - timedelta(hours=lookback_hours)
        recent = [m for m in self.matches if (m["home"] == team or m["away"] == team) and m["datetime"] >= cutoff]
        return {"matches_last_6h": len(recent)}

def build_match_features(fixture: dict, history: TeamHistory) -> dict:
    home, away = fixture["home"], fixture["away"]
    h2h = history.head_to_head(home, away)
    home_form = history.recent_form(home)
    away_form = history.recent_form(away)
    home_fatigue = history.fatigue_score(home)
    away_fatigue = history.fatigue_score(away)

    return {
        **fixture,
        **{f"home_{k}": v for k, v in home_form.items()},
        **{f"away_{k}": v for k, v in away_form.items()},
        **{f"home_{k}": v for k, v in home_fatigue.items()},
        **{f"away_{k}": v for k, v in away_fatigue.items()},
        **h2h,
    }
