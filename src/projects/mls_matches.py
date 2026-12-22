"""MLS regular-season match snapshots, collected directly from the league's JSON feed.

The public MLS schedule is backed by stats-api.mlssoccer.com. Season IDs are
discovered from the competition's season list; the match endpoint is paginated.
Results are reconciled with official standings before replacing installed data.
"""
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json

import pandas as pd
import requests

from projects.competitions import DATA

BASE = "https://stats-api.mlssoccer.com"
COMPETITION_ID = "MLS-COM-000001"
SEASONS_URL = f"{BASE}/competitions/{COMPETITION_ID}/seasons"
LABEL = "MLS official Stats API"
SCHEDULE_URL = "https://www.mlssoccer.com/schedule/scores"
STATS_URL = "https://www.mlssoccer.com/stats/"
ASA_BASE = "https://app.americansocceranalysis.com/api/v1/mls"
ASA_LABEL = "American Soccer Analysis"
ASA_DOCS = "https://app.americansocceranalysis.com/api/v1/__docs__/"
ASA_LICENSE = "https://creativecommons.org/licenses/by-sa/4.0/"
ASA_ALIASES = {
    "Atlanta United FC": "Atlanta United",
    "New York City FC": "New York City Football Club",
    "Portland Timbers FC": "Portland Timbers",
    "New York Red Bulls": "Red Bull New York",
    "Los Angeles FC": "Los Angeles Football Club",
    "Orlando City SC": "Orlando City",
    "St. Louis City SC": "St. Louis CITY SC",
}
MATCH_COLUMNS = [
    "date", "season", "home_team", "away_team", "home_score", "away_score",
    "neutral", "home_shots", "away_shots", "match_id", "home_team_id",
    "away_team_id", "kickoff_utc", "shot_source", "asa_game_id",
]


def _download(url, params=None):
    response = requests.get(url, params=params, timeout=35,
                            headers={"Accept": "application/json"})
    response.raise_for_status()
    receipt = {
        "url": response.url,
        "sha256": hashlib.sha256(response.content).hexdigest(),
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
    }
    return response.json(), receipt


def _seasons():
    payload, receipt = _download(SEASONS_URL)
    return {int(entry["season"]): entry["season_id"] for entry in payload["seasons"]}, receipt


def fetch_season(year, season_id):
    """Fetch every page for a calendar season; fail on repeats or incomplete responses.

    MLS's 2027 Sprint Season is identified separately by its API season ID.
    Future split-year seasons require an explicitly updated date window.
    """
    endpoint = f"{BASE}/matches/seasons/{season_id}"
    params = {
        "match_date[gte]": f"{year}-01-01",
        "match_date[lte]": f"{year}-12-31",
        "competition_id": COMPETITION_ID,
        "per_page": 1000,
    }
    records, receipts, tokens, ids = [], [], set(), set()
    while True:
        payload, receipt = _download(endpoint, params)
        receipts.append(receipt)
        for match in payload["schedule"]:
            match_id = match["match_id"]
            if match_id in ids:
                raise ValueError(f"Duplicate MLS match ID: {match_id}")
            if (match["competition_id"] != COMPETITION_ID or
                    match["season_id"] != season_id or int(match["season"]) != year):
                raise ValueError(f"Outside requested MLS competition/season: {match_id}")
            ids.add(match_id)
            records.append(match)
        token = payload.get("next_page_token")
        if not token:
            break
        if token in tokens:
            raise ValueError("MLS source repeated a pagination token")
        tokens.add(token)
        params["page_token"] = token
    if not records:
        raise ValueError(f"No official MLS schedule rows for {year}")
    return records, receipts


def _kickoff(match):
    kickoff = pd.Timestamp(match["planned_kickoff_time"])
    if pd.isna(kickoff) or kickoff.tzinfo is None:
        raise ValueError(f"Missing UTC kickoff for {match['match_id']}")
    return kickoff.tz_convert("UTC")


def parse_results(records):
    """Completed regular-season matches only, with source IDs and observed scores."""
    rows = []
    now = pd.Timestamp.now(tz="UTC")
    for match in records:
        if match["match_status"] != "finalWhistle":
            continue
        kickoff = _kickoff(match)
        if kickoff > now:
            raise ValueError(f"Future MLS match marked complete: {match['match_id']}")
        hs, aws = match["home_team_goals"], match["away_team_goals"]
        if not all(type(score) is int and score >= 0 for score in (hs, aws)):
            raise ValueError(f"Invalid final scores: {match['match_id']}")
        if match["result"] != f"{hs}:{aws}":
            raise ValueError(f"MLS numeric and display scores disagree: {match['match_id']}")
        if type(match["neutral_venue"]) is not bool:
            raise ValueError(f"Unknown neutral-venue status: {match['match_id']}")
        rows.append(dict(date=kickoff.date().isoformat(), season=str(match["season"]),
                         home_team=match["home_team_name"], away_team=match["away_team_name"],
                         home_score=hs, away_score=aws, neutral=int(match["neutral_venue"]),
                         home_shots=None, away_shots=None, match_id=match["match_id"],
                         home_team_id=match["home_team_id"], away_team_id=match["away_team_id"],
                         kickoff_utc=kickoff.strftime("%Y-%m-%dT%H:%M:%SZ"),
                         shot_source=None, asa_game_id=None))
    return rows


def validate_standings(season_id, rows):
    """Reconcile every club's played matches, W/D/L and goals with the league table."""
    endpoint = f"{BASE}/competitions/{COMPETITION_ID}/seasons/{season_id}/standings"
    payload, receipt = _download(endpoint)
    entries = {entry["team_id"]: entry for table in payload["tables"] for entry in table["entries"]}
    derived = defaultdict(Counter)
    for row in rows:
        for side, opponent in (("home", "away"), ("away", "home")):
            club = derived[row[f"{side}_team_id"]]
            scored, conceded = row[f"{side}_score"], row[f"{opponent}_score"]
            club["games_played"] += 1
            club["wins" if scored > conceded else "draws" if scored == conceded else "losses"] += 1
            club["goals_scored"] += scored
            club["goals_against"] += conceded
    if set(derived) != {club for club, entry in entries.items() if entry["games_played"]}:
        raise ValueError("MLS finished matches and standings cover different clubs")
    fields = ("games_played", "wins", "draws", "losses", "goals_scored", "goals_against")
    for club_id, entry in entries.items():
        differences = {field: (derived[club_id][field], entry[field])
                       for field in fields if derived[club_id][field] != entry[field]}
        if differences:
            raise ValueError(f"MLS scores disagree with standings for {entry['team']}: {differences}")
    return receipt


def enrich_shots(year, rows, team_names, team_receipt):
    """Join observed ASA shot counts to MLS by exact club names, UTC date and score.

    ASA publishes a separate game ID and two team shooting lines per game. A
    missing or inconsistent join leaves the shot fields blank. No xG estimates
    are used as shot counts.
    """
    games, game_receipt = _download(f"{ASA_BASE}/games", {"season_name": year})
    stats, shot_receipt = _download(f"{ASA_BASE}/teams/xgoals", {
        "season_name": year, "stage_name": "Regular Season", "split_by_games": "true",
    })
    game_keys = defaultdict(list)
    for game in games:
        if game["knockout_game"] or game["status"] != "FullTime":
            continue
        if str(game["season_name"]) != str(year):
            raise ValueError(f"Unexpected ASA season on game {game['game_id']}")
        date = pd.Timestamp(game["date_time_utc"]).tz_convert("UTC").date().isoformat()
        key = (date, team_names[game["home_team_id"]], team_names[game["away_team_id"]],
               game["home_score"], game["away_score"])
        game_keys[key].append(game)
    shot_lines = {}
    for line in stats:
        key = (line["game_id"], line["team_id"])
        if key in shot_lines:
            raise ValueError(f"Duplicate ASA shot line: {key}")
        shot_lines[key] = line
    matched = 0
    for row in rows:
        key = (row["date"], row["home_team"], row["away_team"],
               row["home_score"], row["away_score"])
        candidates = game_keys[key]
        if len(candidates) != 1:
            continue
        game = candidates[0]
        gid = game["game_id"]
        home = shot_lines.get((gid, game["home_team_id"]))
        away = shot_lines.get((gid, game["away_team_id"]))
        if home is None or away is None:
            continue
        hs, aws = home["shots_for"], away["shots_for"]
        if not all(type(count) is int and count >= 0 for count in
                   (hs, aws, home["shots_against"], away["shots_against"])):
            raise ValueError(f"Invalid ASA shot counts: {gid}")
        if hs != away["shots_against"] or aws != home["shots_against"]:
            raise ValueError(f"Inconsistent ASA shot lines: {gid}")
        row.update(home_shots=hs, away_shots=aws, shot_source=ASA_LABEL, asa_game_id=gid)
        matched += 1
    return {
        "source": ASA_LABEL, "license": "CC BY-SA 4.0", "license_url": ASA_LICENSE,
        "team_request": team_receipt, "games_request": game_receipt,
        "shots_request": shot_receipt, "matches_with_observed_shots": matched,
        "matches_without_shots": len(rows) - matched,
        "join_rule": "Both official club names (explicit aliases), UTC date and final score must match exactly and both ASA shooting lines must reconcile.",
    }


def _write_json(path, payload):
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def refresh_matches(years):
    """Refresh selected seasons while retaining earlier, separately attributed snapshots."""
    path = DATA / "mls_matches.csv"
    previous = pd.read_csv(path, dtype={"season": str}).reindex(columns=MATCH_COLUMNS) if path.exists() else pd.DataFrame(columns=MATCH_COLUMNS)
    meta = json.loads(path.with_suffix(".json").read_text(encoding="utf-8")) if path.exists() else {}
    seasons, index_receipt = _seasons()
    provenance = dict(meta.get("season_provenance", {}))
    teams, team_receipt = _download(f"{ASA_BASE}/teams")
    team_names = {team["team_id"]: ASA_ALIASES.get(team["team_name"], team["team_name"])
                  for team in teams}
    frames = []
    selected = set()
    for year in sorted(set(years)):
        if year not in seasons:
            raise ValueError(f"No official MLS season ID for {year}")
        season_id = seasons[year]
        records, receipts = fetch_season(year, season_id)
        rows = parse_results(records)
        if not rows:
            if year <= datetime.now(timezone.utc).year:
                raise ValueError(f"No completed MLS matches returned for {year}")
            print(f"MLS {year}: schedule published, no completed matches yet")
            continue
        standings_receipt = validate_standings(season_id, rows)
        selected.add(str(year))
        shot_provenance = enrich_shots(year, rows, team_names, team_receipt)
        new = pd.DataFrame(rows, columns=MATCH_COLUMNS)
        # A completed fixture should not silently disappear on refresh.
        installed = previous[previous.season == str(year)]
        if not set(installed.match_id).issubset(new.match_id):
            raise ValueError(f"MLS {year}: refreshed source omitted installed completed matches")
        if not installed.empty:
            shared = installed.merge(new, on="match_id", suffixes=("_old", "_new"))
            for field in ("home_score", "away_score"):
                if not shared[f"{field}_old"].eq(shared[f"{field}_new"]).all():
                    raise ValueError(f"MLS {year}: official scores changed for installed matches; audit before replacing")
            if not set(installed.loc[installed.home_shots.notna(), "match_id"]).issubset(
                    new.loc[new.home_shots.notna(), "match_id"]):
                raise ValueError(f"MLS {year}: refresh lost previously observed shot data")
        frames.append(new)
        provenance[str(year)] = {
            "source": LABEL, "season_id": season_id, "completed_matches": len(rows),
            "first_match": new.date.min(), "latest_match": new.date.max(),
            "schedule_requests": receipts, "standings_request": standings_receipt,
            "shot_provenance": shot_provenance,
            "validation": "Games played, wins, draws, losses, goals for and against agree with official standings for every club.",
        }
        print(f"MLS {year}: {len(rows)} completed matches, reconciled with official standings; "
              f"{shot_provenance['matches_with_observed_shots']} with validated ASA shooting data")
    if not frames:
        return
    if not previous.empty:
        frames.insert(0, previous[~previous.season.isin(selected)])
    combined = pd.concat(frames, ignore_index=True)[MATCH_COLUMNS]
    combined = combined.sort_values(["date", "kickoff_utc", "match_id"]).reset_index(drop=True)
    for column in ("home_shots", "away_shots"):
        combined[column] = combined[column].astype("Int64")
    if combined.match_id.duplicated().any() or len(combined) < 100:
        raise ValueError("MLS result snapshot includes duplicates or too few completed matches")
    DATA.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    combined.to_csv(temporary, index=False)
    metadata = {
        "kind": "historical", "source": f"{LABEL} + {ASA_LABEL} (shots)",
        "urls": [SCHEDULE_URL, STATS_URL, SEASONS_URL] + [
            item["url"] for spec in provenance.values()
            for item in [*spec["schedule_requests"], spec["standings_request"]]],
        "shot_source": {
            "source": ASA_LABEL, "url": ASA_DOCS, "license": "CC BY-SA 4.0", "license_url": ASA_LICENSE,
            "attribution": "Shot counts from American Soccer Analysis; joined to MLS match data. "
                           "The ASA-derived shot fields (and their adaptations) are licensed under CC BY-SA 4.0.",
        },
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "season_index_request": index_receipt,
        "season_sources": {season: f"{LABEL} + {ASA_LABEL} (shots)" if "shot_provenance" in spec else LABEL
                           for season, spec in provenance.items()},
        "season_provenance": provenance,
        "latest_match": combined.date.max(),
        "target": "Official MLS regular-season results in regulation time; MLS Cup Playoffs and other tournaments excluded.",
        "note": "Season labels denote MLS calendar years through 2027 Sprint Season. Match dates use UTC kickoff dates. "
                "Club names and identifiers are those published by MLS. Observed shot counts from American Soccer Analysis "
                "are joined by exact UTC date, teams and score, with two-team counts reconciled. "
                "Unmatched shot counts remain empty. Every selected season is checked against official standings.",
    }
    metadata["urls"].extend([ASA_DOCS, ASA_LICENSE])
    metadata["urls"].extend(dict.fromkeys(
        spec["shot_provenance"][key]["url"] for spec in provenance.values()
        if "shot_provenance" in spec for key in ("team_request", "games_request", "shots_request")))
    metadata["csv_sha256"] = hashlib.sha256(temporary.read_bytes()).hexdigest()
    temporary.replace(path)
    _write_json(path.with_suffix(".json"), metadata)


def refresh_fixtures(year):
    """Save observed upcoming regular-season fixtures, retaining exact UTC kickoff times."""
    seasons, index_receipt = _seasons()
    if year not in seasons:
        raise ValueError(f"No official MLS season ID for {year}")
    records, receipts = fetch_season(year, seasons[year])
    matches = []
    now = pd.Timestamp.now(tz="UTC")
    for match in records:
        if match["match_status"] != "scheduled" or not match["match_scheduled"]:
            continue
        kickoff = _kickoff(match)
        if kickoff <= now:
            continue
        matches.append(dict(id=match["match_id"], utcDate=kickoff.strftime("%Y-%m-%dT%H:%M:%SZ"),
                            matchday=match["match_day"], status="SCHEDULED",
                            homeTeam={"id": match["home_team_id"], "name": match["home_team_name"]},
                            awayTeam={"id": match["away_team_id"], "name": match["away_team_name"]}))
    matches.sort(key=lambda match: (match["utcDate"], match["id"]))
    path = DATA / "mls_fixtures.json"
    if not matches and path.exists():
        installed = json.loads(path.read_text(encoding="utf-8"))
        future = any(pd.Timestamp(match["utcDate"]) > now for match in installed["matches"])
        if future:
            print(f"MLS {year}: no confirmed future fixtures; preserved installed future schedule")
            return
    if not matches and year < max(seasons):
        refresh_fixtures(min(season for season in seasons if season > year))
        return
    payload = {
        "source": LABEL, "url": SCHEDULE_URL, "source_url": SCHEDULE_URL,
        "urls": [SCHEDULE_URL, SEASONS_URL, *[receipt["url"] for receipt in receipts]],
        "retrieved_at": datetime.now(timezone.utc).isoformat(), "season": str(year),
        "season_id": seasons[year],
        "season_index_request": index_receipt, "schedule_requests": receipts,
        "source_schedule_rows": len(records),
        "unconfirmed_schedule_rows": sum(match["match_status"] == "scheduled" and not match["match_scheduled"]
                                         for match in records),
        "note": "Only official regular-season schedule entries explicitly marked scheduled and with future UTC kickoff times are included. "
                "Entries whose kickoff is unconfirmed by MLS are omitted.",
        "matches": matches,
    }
    DATA.mkdir(parents=True, exist_ok=True)
    _write_json(path, payload)
    print(f"MLS {year}: {len(matches)} scheduled fixtures from official MLS API")
