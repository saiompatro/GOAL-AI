"""Refresh the international results and the completed 2026 World Cup archive.

Source: martj42/international_results (CC0). The default revision is the audited
snapshot bundled with the project. Pass --revision master to request a newer one.
"""
import argparse
from datetime import datetime, timezone
import hashlib
from io import BytesIO
import json
from pathlib import Path

import pandas as pd
import requests

from tournament_form import compute

DATA = Path(__file__).resolve().parents[1] / "data"
BASE = "https://raw.githubusercontent.com/martj42/international_results"
REVISION = "ca84241bb3eed854a1956a2fab442fe4daad40dd"


def refresh(revision):
    files, frames, sources = {}, {}, {}
    for name in ("results", "shootouts", "goalscorers"):
        url = f"{BASE}/{revision}/{name}.csv"
        response = requests.get(url, timeout=60)
        response.raise_for_status()
        blob = response.content
        frame = pd.read_csv(BytesIO(blob))
        old = pd.read_csv(DATA / f"{name}.csv")
        if not set(old.columns).issubset(frame.columns) or len(frame) < len(old) * .95:
            raise ValueError(f"Unexpected schema or row count for {name}")
        if pd.to_datetime(frame.date, errors="raise").max() < pd.to_datetime(old.date).max():
            raise ValueError(f"{name} download is older than the installed snapshot")
        frames[name], files[name] = frame, blob
        sources[name] = {"url": url, "rows": len(frame), "sha256": hashlib.sha256(blob).hexdigest(),
                         "through": str(frame.date.max())}
    results = frames["results"].dropna(subset=["home_score", "away_score"])
    wc = results[(results.date.str.startswith("2026-")) & (results.tournament == "FIFA World Cup")]
    if len(wc) != 104 or wc.date.max() != "2026-07-19":
        raise ValueError(f"Expected the completed 104-match 2026 World Cup archive; received {len(wc)}")
    if wc.duplicated(["date", "home_team", "away_team"]).any():
        raise ValueError("Duplicate World Cup match")
    shootout = frames["shootouts"].set_index(["date", "home_team", "away_team"]).winner.to_dict()
    records, form_input = [], []
    for row in wc.itertuples(index=False):
        hs, aws = int(row.home_score), int(row.away_score)
        winner = shootout.get((row.date, row.home_team, row.away_team))
        side = "HOME_TEAM" if hs > aws or winner == row.home_team else "AWAY_TEAM" if aws > hs or winner == row.away_team else "DRAW"
        records.append(dict(date=row.date, home=row.home_team, away=row.away_team, home_goals=hs, away_goals=aws))
        form_input.append(dict(homeTeam={"name": row.home_team}, awayTeam={"name": row.away_team},
                               score={"fullTime": {"home": hs, "away": aws}, "winner": side}))
    for name, blob in files.items():
        path = DATA / f"{name}.csv"
        temp = path.with_suffix(".tmp")
        temp.write_bytes(blob)
        temp.replace(path)
    for name, value in (("wc_matches", records), ("tournament_form", compute(form_input)), ("international_source", {
        "repository": "https://github.com/martj42/international_results", "license": "CC0-1.0",
        "revision": revision, "retrieved_at": datetime.now(timezone.utc).isoformat(), "files": sources,
        "world_cup_matches": len(records), "score_definition": "Full-time score including extra time, excluding shootouts."})):
        path = DATA / f"{name}.json"
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
    print(f"International results through {results.date.max()}; archived {len(records)} World Cup matches.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", default=REVISION)
    refresh(parser.parse_args().revision)
