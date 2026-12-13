# Match Room

## Every morning
1. Open `paste.txt`, delete what's there, paste the league page (results and upcoming matches), and commit.
2. Wait about a minute.
3. Open `reports/latest.md` for the picks and the Gemini alarms.

Results are remembered in `data/history.csv`, so you only need to paste each one once.

## Rules
- 5 picks, or no picks that day.
- No player more than 3 times.
- Estimated draw risk under 14%.
- Each player needs at least 10 saved games, one of them from the last 3 days.
- Kickoffs at least 30 minutes apart, spread across the day where possible.
- Stop for the day after a draw.
- No picks if games rated this way have been drawing too often to break even.

The draw risk is a rough estimate that hasn't been tested. At odds of 1.13, a bet only breaks even if the draw risk is under 11.5%.

Settings are at the top of `predict.py`.
