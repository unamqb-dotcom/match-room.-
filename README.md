# Match Room

## Every morning
1. Open `paste.txt`, delete what's there, paste the league page (results and upcoming matches), and commit.
2. Wait about a minute.
3. Open `reports/latest.md` for the picks and the Gemini alarms.

Results are remembered in `data/history.csv`, so you only need to paste each one once.

## The AIs
Gemini, GPT-OSS, Qwen, Mistral and OpenRouter pick from the matches, read each other's reasons, then vote. The discussion is in the report.
GPT-OSS and Qwen share the Groq key, and OpenRouter uses whichever free model it has available. They need four secrets in GitHub (Settings, Secrets and variables, Actions): `GEMINI_API_KEY`, `GROQ_API_KEY`, `MISTRAL_API_KEY` and `OPENROUTER_API_KEY`.

To run without pasting again: Actions, Match Room Daily Predictions, Run workflow.

## Rules
- 3 picks every day when enough upcoming matches fit.
- No player more than 3 times.
- Kickoffs at least 30 minutes apart.
- Stop for the day after a draw.
- The report says "Not safe" when past games have been drawing too often to break even.

The draw risk is a rough estimate. At odds of 1.13, a bet only breaks even if the draw risk is under 11.5%. More AIs don't change that.

Every day's picks are saved in `data/picks.csv` and checked against results you paste later. See "Accuracy so far" in the report.

Settings are at the top of `predict.py` and `council.py`.
