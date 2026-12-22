"""Fetch historical club-league match results for the league predictor.

Pulls season-by-season results from the footballcsv/cache.footballdata GitHub
mirror of football-data.co.uk (results back to 1993-94, updated ~weekly) and
writes one consolidated CSV per league to data/club/<key>_results.csv.

Seasons newer than the mirror's last one are appended from the workspace
match dataset (data/analytics/<key>_matches.csv); see top_up_from_workspace().

Add a league by adding an entry to LEAGUES — `code` is the footballcsv file
stem for that competition (see footballcsv/cache.footballdata's README for
the full list: eng.1 Premier League, es.1 La Liga, it.1 Serie A, de.1
Bundesliga, fr.1 Ligue 1, ...).

`home_adv` is a per-league Elo constant (the home-advantage rating bonus),
fit once with `fit_home_advantage()` below from that league's own results
and hardcoded here, rather than reusing the Premier League's eyeballed
70 for every league — the historical home-win rate that implies genuinely
differs by league (e.g. Ligue 1 and La Liga run several points stronger
than the Bundesliga in this data).
"""
import os
import csv
import math
import datetime
import requests

BASE = "https://raw.githubusercontent.com/footballcsv/cache.footballdata/master"
FIRST_SEASON = 1993
OUT_DIR = os.path.join(os.path.dirname(__file__), "..", "data", "club")

LEAGUES = {
    # premier_league keeps its original eyeballed 70/20 (baked into the
    # already-trained, documented model); fit_home_advantage() on its own
    # results actually comes out at ~61 — left as-is here to avoid silently
    # changing a shipped model's behaviour, but worth revisiting together
    # with a retrain if the Premier League model is ever retuned.
    "premier_league": {"name": "Premier League", "country": "England", "code": "eng.1",
                       "home_adv": 70, "k": 20},
    # home_adv below is fit_home_advantage() over each league's full results
    # history (see that function) — not eyeballed, since home-field strength
    # genuinely differs by league/country.
    "la_liga": {"name": "La Liga", "country": "Spain", "code": "es.1",
               "home_adv": 72, "k": 20},
    "serie_a": {"name": "Serie A", "country": "Italy", "code": "it.1",
               "home_adv": 67, "k": 20},
    "bundesliga": {"name": "Bundesliga", "country": "Germany", "code": "de.1",
                   "home_adv": 64, "k": 20},
    "ligue_1": {"name": "Ligue 1", "country": "France", "code": "fr.1",
               "home_adv": 73, "k": 20},
}


def season_label(start_year):
    return f"{start_year}-{str(start_year + 1)[-2:]}"


def fetch_league(code):
    """All available season files for a footballcsv league code, oldest first."""
    rows = []
    this_year = datetime.date.today().year
    for year in range(FIRST_SEASON, this_year + 1):
        season = season_label(year)
        r = requests.get(f"{BASE}/{season}/{code}.csv", timeout=30)
        if r.status_code != 200:
            continue
        for row in csv.DictReader(r.text.splitlines()):
            ft = (row.get("FT") or "").strip()
            if "-" not in ft:
                continue  # postponed / unplayed
            hg, ag = ft.split("-", 1)
            try:
                hg, ag = int(hg), int(ag)
            except ValueError:
                continue
            date = datetime.datetime.strptime(row["Date"].strip(), "%a %b %d %Y").date()
            rows.append({"date": date.isoformat(), "season": season,
                        "home_team": row["Team 1"].strip(), "away_team": row["Team 2"].strip(),
                        "home_score": hg, "away_score": ag})
    rows.sort(key=lambda r: r["date"])
    return rows


def top_up_from_workspace(key, rows):
    """Append seasons the footballcsv mirror does not carry yet.

    The mirror stopped at 2023-24. data/analytics/<key>_matches.csv (kept current
    by src/projects/refresh_data.py) uses the same football-data.co.uk club
    names, so its later seasons extend this history without a second name map.
    Existing fixtures are preserved, and missing fixtures in the newest season are appended.
    """
    path = os.path.join(os.path.dirname(__file__), "..", "data", "analytics", f"{key}_matches.csv")
    if not os.path.exists(path):
        return rows, []
    have = {(r["season"], r["home_team"], r["away_team"]) for r in rows}
    last = max((r["season"] for r in rows), default="")
    added, seasons = [], set()
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["season"] < last or (row["season"], row["home_team"], row["away_team"]) in have:
                continue
            added.append({"date": row["date"], "season": row["season"],
                          "home_team": row["home_team"], "away_team": row["away_team"],
                          "home_score": int(float(row["home_score"])),
                          "away_score": int(float(row["away_score"]))})
            seasons.add(row["season"])
    rows = sorted(rows + added, key=lambda r: r["date"])
    return rows, sorted(seasons)


def fit_home_advantage(rows):
    """Empirical Elo home-advantage bonus implied by a league's raw results,
    independent of the per-match ML model: if home and away sides were equal
    strength on average, home_score (win=1/draw=0.5/loss=0, averaged over all
    matches) is exactly the Elo win-expectancy of `home_adv` rating points at
    zero rating difference, so home_adv = 400 * log10(s / (1 - s)).
    Used once per new league to seed LEAGUES[...]['home_adv'] instead of
    reusing the Premier League's constant for every competition.
    """
    s = sum((1.0 if r["home_score"] > r["away_score"] else
             0.5 if r["home_score"] == r["away_score"] else 0.0) for r in rows) / len(rows)
    s = min(max(s, 0.01), 0.99)
    return 400 * math.log10(s / (1 - s))


def main():
    import sys
    os.makedirs(OUT_DIR, exist_ok=True)
    installed = "--installed" in sys.argv
    keys = [key for key in sys.argv[1:] if key != "--installed"] or list(LEAGUES.keys())
    for key in keys:
        info = LEAGUES[key]
        if installed:
            with open(os.path.join(OUT_DIR, f"{key}_results.csv"), newline="", encoding="utf-8") as f:
                rows = [{**r, "home_score": int(r["home_score"]), "away_score": int(r["away_score"])} for r in csv.DictReader(f)]
        else:
            rows = fetch_league(info["code"])
        rows, topped_up = top_up_from_workspace(key, rows)
        if topped_up:
            print(f"{info['name']}: added {', '.join(topped_up)} from data/analytics")
        if not rows:
            print(f"{info['name']}: no data fetched, skipping")
            continue
        out = os.path.join(OUT_DIR, f"{key}_results.csv")
        with open(out, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=["date", "season", "home_team", "away_team",
                                              "home_score", "away_score"])
            w.writeheader()
            w.writerows(rows)
        seasons = sorted({r["season"] for r in rows})
        print(f"{info['name']}: {len(rows)} matches, seasons {seasons[0]}..{seasons[-1]} -> {out}"
              f"  (fit home_adv={fit_home_advantage(rows):.1f})")


if __name__ == "__main__":
    main()
