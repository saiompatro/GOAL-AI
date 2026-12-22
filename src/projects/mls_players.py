"""Build the MLS valuation and scouting snapshots from official observed data.

Run after refreshing MLS matches: python src/projects/mls_players.py --download
Downloaded responses are cached locally and their digests are recorded in the
dataset provenance. Historical valuation inputs use the existing pinned audit.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import threading
import time
import unicodedata

import numpy as np
import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from projects.competitions import ROOT, DATA
from projects.mls_matches import COMPETITION_ID, SEASONS_URL
from projects.prepare_player_data import BASIC, SOURCE_URL, attach_values, unique_labels
from projects.refresh_data import write_dataset

RAW = ROOT / "data/raw/player_sources"
PROFILE_CACHE = RAW / "mls_profile_cache"
PAGE_SIZE = 1200
YEARS = range(2021, 2027)
STATS_PAGE = "https://www.mlssoccer.com/stats/players/"
STATS_ENDPOINT = "https://sportapi.mlssoccer.com/api/stats/players/competition/{competition}/season/{season}/order/goals/desc?pageSize={size}&page={page}"
PROFILE_ENDPOINT = "https://stats-api.mlssoccer.com/players/{player_id}"
FIELD_MAP = {
    "normalized_player_minutes": "minutes", "goals": "goals", "assists": "assists",
    "shots_at_goal_sum": "shots", "assists_shot_at_goal": "shot_assists",
    "passes_successful_sum": "passes_completed", "defensive_clearances": "clearances",
    "tackling_games_air_won": "aerial_duels_won",
}
STYLE = list(FIELD_MAP.values())[1:]
POSITIONS = {"goalkeeper": "GK", "defense": "DF", "midfield": "MF", "offense": "FW"}
# Historical Transfermarkt valuation names vary across years. Match the dated
# club name (not its current-club ID, which may reflect a later transfer).
CLUB_ALIASES = {
    "Atlanta United FC": "ATL", "Austin FC": "ATX", "Charlotte FC": "CLT",
    "Chicago Fire": "CHI", "Chicago Fire FC": "CHI", "FC Cincinnati": "CIN",
    "Colorado Rapids": "COL", "Columbus Crew": "CLB", "Columbus Crew SC": "CLB",
    "D.C. United": "DC", "FC Dallas": "DAL", "Houston Dynamo": "HOU",
    "Houston Dynamo FC": "HOU", "Inter Miami CF": "MIA", "Los Angeles FC": "LAFC",
    "Los Angeles Galaxy": "LA", "Minnesota United FC": "MIN", "Montreal Impact": "MTL",
    "CF Montréal": "MTL", "Nashville SC": "NSH", "New England Revolution": "NE",
    "New York City FC": "NYC", "New York Red Bulls": "RBNY", "Red Bull New York": "RBNY",
    "Orlando City SC": "ORL", "Philadelphia Union": "PHI", "Portland Timbers": "POR",
    "Real Salt Lake City": "RSL", "San Diego FC": "SD", "San Jose Earthquakes": "SJ",
    "Seattle Sounders FC": "SEA", "Sporting Kansas City": "SKC",
    "St. Louis CITY SC": "STL", "Toronto FC": "TOR", "Vancouver Whitecaps FC": "VAN",
}
_http = threading.local()


def get(url):
    if not hasattr(_http, "session"):
        _http.session = requests.Session()
        _http.session.mount("https://", HTTPAdapter(max_retries=Retry(
            total=4, backoff_factor=1, status_forcelist=[429, 500, 502, 503, 504])))
    response = _http.session.get(url, timeout=45)
    response.raise_for_status()
    return response.content


def cached(path, url, download, refresh=False):
    if not path.exists() or refresh:
        if not download:
            raise ValueError(f"Missing {path.name}; rerun with --download")
        content = get(url)
        json.loads(content)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_bytes(content)
        temporary.replace(path)
    return path.read_bytes()


def digest(content):
    return hashlib.sha256(content).hexdigest()


def receipt(path, url, content):
    return {
        "url": url, "sha256": digest(content), "bytes": len(content),
        "collected_at": datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(),
    }


def audited_input(name, download):
    manifest = json.loads((ROOT / "docs/player-source-manifest.json").read_text())
    entry = next(item for item in manifest["files"] if Path(item["local_path"]).name == name)
    path = ROOT / entry["local_path"]
    if not path.exists() and download:
        content = get(entry["download_url"])
        if digest(content) != entry["sha256"]:
            raise ValueError(f"Source changed: {name}; audit the new snapshot first")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    if not path.exists() or digest(path.read_bytes()) != entry["sha256"]:
        raise ValueError(f"Missing or invalid audited input {name}; rerun with --download")
    return path, {"url": entry["download_url"], "sha256": entry["sha256"], "bytes": entry["bytes"]}


def season_stats(year, season_id, download, refresh=False):
    pages, entries = [], []
    page = 1
    while True:
        suffix = "" if page == 1 else f"_page{page}"
        path = RAW / f"mls_official_{year}{suffix}.json"
        url = STATS_ENDPOINT.format(competition=COMPETITION_ID, season=season_id, size=PAGE_SIZE, page=page)
        content = cached(path, url, download, refresh)
        records = json.loads(content)
        if not isinstance(records, list):
            raise ValueError(f"Unexpected official player-statistics payload for {year}")
        entries.append({**receipt(path, url, content), "rows": len(records)})
        pages.extend(records)
        if len(records) < PAGE_SIZE:
            break
        page += 1
    df = pd.DataFrame(pages)
    if (df.empty or df.duplicated(["player_id", "team_id"]).any()
            or set(df.season) != {year} or set(df.season_id) != {season_id}
            or set(df.competition_id) != {COMPETITION_ID}):
        raise ValueError(f"Invalid or duplicate player-club rows in MLS {year}")
    fields = [*FIELD_MAP, "own_goals", "matches_played"]
    numeric = df[fields].to_numpy(dtype=float)
    if not np.isfinite(numeric).all() or (numeric < 0).any():
        raise ValueError(f"Missing or invalid official statistics in MLS {year}")
    return df, entries


def validate_coverage(stats, matches, year):
    """Cross-check team coverage, official goals and normalized player minutes."""
    if not len(matches):
        raise ValueError(f"No verified MLS {year} match results; refresh matches first")
    clubs = set(matches.home_team_id) | set(matches.away_team_id)
    if set(stats.team_id) != clubs:
        raise ValueError(f"Player statistics and verified MLS {year} clubs disagree")
    expected_goals = int(matches.home_score.sum() + matches.away_score.sum())
    if int(stats.goals.sum() + stats.own_goals.sum()) != expected_goals:
        raise ValueError(f"Player statistics and verified MLS {year} scores disagree")
    # Both teams normally field 11 players for 90 minutes; sendings-off reduce
    # official player minutes. A wide bound detects missing pages or game data.
    actual_minutes = int(stats.normalized_player_minutes.sum())
    full_minutes = len(matches) * 22 * 90
    if not 0.95 <= actual_minutes / full_minutes <= 1.01:
        raise ValueError(f"Player minutes do not cover verified MLS {year} matches")
    return {"player_club_rows": len(stats), "matched_clubs": len(clubs),
            "goals_including_own_goals": expected_goals, "normalized_minutes": actual_minutes,
            "match_rows": len(matches), "full_match_minutes": full_minutes}


def player_profiles(ids, download):
    def load(player_id):
        path = PROFILE_CACHE / f"{player_id}.json"
        url = PROFILE_ENDPOINT.format(player_id=player_id)
        missing = not path.exists()
        try:
            data = cached(path, url, download)
        except requests.HTTPError as exc:
            if exc.response.status_code != 404:
                raise
            # Cache the actual provider response so a confirmed missing profile
            # is reproducible without requerying the endpoint on every build.
            data = exc.response.content
            json.loads(data)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        finally:
            if missing and download:
                time.sleep(0.2)
        profile = json.loads(data)
        available = "history" in profile or "latest" in profile
        return player_id, profile if available else None, receipt(path, url, data)

    profiles, receipts = {}, {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        for index, (player_id, data, entry) in enumerate(pool.map(load, sorted(ids)), 1):
            if data is not None:
                profiles[player_id] = data
            receipts[player_id] = entry
            if index % 250 == 0:
                print(f"MLS profiles: {index}/{len(ids)} checked", flush=True)
    # Record a canonical digest of the complete profile response inventory. IDs
    # in the output CSVs identify the individual official profile endpoint.
    inventory = "\n".join(f"{key} {entry['sha256']}" for key, entry in sorted(receipts.items()))
    return profiles, {
        "url_template": PROFILE_ENDPOINT, "requested_ids": len(ids), "successful_ids": len(profiles),
        "inventory_sha256": digest(inventory.encode()), "inventory_format": "Sorted player ID, space, response SHA-256, newline-separated; includes confirmed unavailable profiles",
        "first_collected_at": min(e["collected_at"] for e in receipts.values()),
        "last_collected_at": max(e["collected_at"] for e in receipts.values()),
    }


def normalize(name):
    return "".join(char for char in unicodedata.normalize("NFKD", str(name).casefold()) if char.isalnum())


def profile_fields(profile, player_id, club_id, is_keeper, cutoff):
    records = [*profile.get("history", []), profile.get("latest") or {}]
    records = [r for r in records if r.get("player_id") == player_id]
    club_records = [r for r in records if r.get("club_id") == club_id]
    dates = {r.get("birth_date") for r in records if r.get("birth_date")}
    positions = {POSITIONS.get(r.get("playing_position_english")) for r in club_records}
    positions.discard(None)
    if len(dates) != 1 or len(positions) != 1:
        return None
    position = positions.pop()
    if (position == "GK") != bool(is_keeper):
        return None
    dob = pd.Timestamp(dates.pop())
    age = cutoff.year - dob.year - ((cutoff.month, cutoff.day) < (dob.month, dob.day))
    names = {normalize(r["name"]) for r in records if r.get("name")}
    return (dob, int(age), position, names) if 14 <= age <= 50 else None


def display_name(row):
    tokens = [row.player_first_name, row.player_last_name]
    full_name = " ".join(str(token).strip() for token in tokens if pd.notna(token))
    return str(row.player_alias).strip() if pd.notna(row.player_alias) and str(row.player_alias).strip() else full_name


def aggregate(year, stats, matches, profiles):
    cutoff = pd.to_datetime(matches.date).max()
    names = dict(zip(matches.home_team_id, matches.home_team))
    names.update(zip(matches.away_team_id, matches.away_team))
    stats = stats[stats.normalized_player_minutes > 0].copy()
    stats["display_name"] = stats.apply(display_name, axis=1)
    if stats.display_name.eq("").any():
        raise ValueError(f"Missing official player name in MLS {year}")
    rows, omitted = [], 0
    for player_id, group in stats.groupby("player_id"):
        primary = group.sort_values(["normalized_player_minutes", "team_id"]).iloc[-1]
        fields = profile_fields(profiles.get(player_id, {}), player_id, primary.team_id, primary.goal_keeper, cutoff)
        if fields is None:
            omitted += 1
            continue
        dob, age, position, aliases = fields
        values = {target: int(group[source].sum()) for source, target in FIELD_MAP.items()}
        rows.append({"mls_player_id": player_id, "player": primary.display_name,
                     "team": names[primary.team_id], "season": str(year), "position": position,
                     "age": age, "birth_date": dob, "feature_cutoff": cutoff,
                     "club_codes": frozenset(group.team_three_letter_code),
                     "aliases": aliases | {normalize(n) for n in group.display_name}, **values})
    return pd.DataFrame(rows), omitted


def valuation_rows(stats, directory, values):
    profiles = pd.read_csv(directory, usecols=["player_id", "name", "first_name", "last_name", "date_of_birth"])
    profiles["birth_date"] = pd.to_datetime(profiles.date_of_birth).dt.normalize()
    by_dob = {dob: group for dob, group in profiles.dropna(subset=["birth_date"]).groupby("birth_date")}
    clubs = values.copy()
    clubs["club_code"] = clubs.current_club_name.map(CLUB_ALIASES)
    clubs = {key: group for key, group in clubs.dropna(subset=["club_code"]).groupby("player_id")}
    matched, misses = [], {}
    for row in stats.itertuples(index=False):
        candidates = by_dob.get(row.birth_date)
        if candidates is None:
            continue
        verified = []
        for candidate in candidates.itertuples(index=False):
            candidate_names = {normalize(candidate.name), normalize(f"{candidate.first_name or ''} {candidate.last_name or ''}")}
            if not row.aliases.intersection(candidate_names):
                continue
            history = clubs.get(candidate.player_id)
            if history is None:
                continue
            dated = history[history.valuation_date.between(pd.Timestamp(f"{row.season}-01-01"), row.feature_cutoff + pd.Timedelta(days=90))]
            if dated.club_code.isin(row.club_codes).any():
                verified.append(candidate.player_id)
        if len(verified) == 1:
            matched.append({"mls_player_id": row.mls_player_id, "season": row.season, "player_id": verified[0]})
    links = pd.DataFrame(matched)
    if links.empty:
        raise ValueError("No date-, name- and club-validated MLS player identities")
    # Exclude crosswalk ambiguities across seasons in either direction.
    bad_mls = links.groupby("mls_player_id").player_id.nunique().loc[lambda n: n > 1].index
    bad_tm = links.groupby("player_id").mls_player_id.nunique().loc[lambda n: n > 1].index
    links = links[~links.mls_player_id.isin(bad_mls) & ~links.player_id.isin(bad_tm)]
    labelled = stats.merge(links, on=["mls_player_id", "season"], validate="one_to_one")
    # The anchored Transfermarkt profile name is stable across regular seasons.
    canonical_names = profiles.set_index("player_id").name
    labelled["player"] = labelled.player_id.map(canonical_names).fillna(labelled.player)
    labelled = unique_labels(labelled, "player_id")
    targets = values[["player_id", "valuation_date", "market_value_eur_m"]]
    result = attach_values(labelled, targets).dropna(subset=["market_value_eur_m", "valuation_date"])
    result = result[result.market_value_eur_m.gt(0)].copy()
    for season, group in stats.groupby("season"):
        count = len(result[result.season == season])
        misses[season] = {"observed_profiles": len(group),
                          "linked_identities": int((labelled.season == season).sum()),
                          "rows_with_dated_target": count}
    return result, misses


def build(download=False, refresh=False):
    download = download or refresh
    matches = pd.read_csv(DATA / "mls_matches.csv")
    match_meta = json.loads((DATA / "mls_matches.json").read_text())
    season_path = RAW / "mls_player_seasons.json"
    season_data = cached(season_path, SEASONS_URL, download, refresh)
    season_ids = {int(s["season"]): s["season_id"] for s in json.loads(season_data)["seasons"]}
    all_stats, sources, profile_ids = {}, {}, set()
    for year in YEARS:
        season_matches = matches[matches.season == year]
        stats, pages = season_stats(year, season_ids[year], download, refresh)
        # MLS 2021-26 regular seasons are complete only at 34 played games per
        # club, with verified official schedule and standings in the match file.
        team_counts = pd.concat([season_matches.home_team_id, season_matches.away_team_id]).value_counts()
        if not len(team_counts) or not team_counts.eq(34).all():
            raise ValueError(f"MLS {year} regular season is incomplete")
        coverage = validate_coverage(stats, season_matches, year)
        sources[str(year)] = {"season_id": season_ids[year], "requests": pages, "coverage": coverage,
                              "feature_cutoff": str(season_matches.date.max())}
        all_stats[year] = stats
        profile_ids.update(stats.loc[stats.normalized_player_minutes > 0, "player_id"])
    profiles, profile_source = player_profiles(profile_ids, download)
    frames = []
    for year, stats in all_stats.items():
        frame, excluded = aggregate(year, stats, matches[matches.season == year], profiles)
        sources[str(year)]["excluded_missing_or_ambiguous_profile"] = excluded
        frames.append(frame)
    observed = pd.concat(frames, ignore_index=True)
    # Keep the season-specific name from the league, use IDs to disambiguate
    # distinct people with equal display names.
    observed = unique_labels(observed, "mls_player_id")
    profiles_path, profiles_input = audited_input("players.csv.gz", download)
    valuation_path, valuation_input = audited_input("player_valuations.csv.gz", download)
    values = pd.read_csv(valuation_path, usecols=["player_id", "date", "market_value_in_eur", "current_club_name"])
    values["valuation_date"] = pd.to_datetime(values.date)
    values["market_value_eur_m"] = values.market_value_in_eur / 1e6
    if values.duplicated(["player_id", "valuation_date"]).any():
        raise ValueError("Ambiguous dated valuation records")
    labelled, linkage = valuation_rows(observed, profiles_path, values)
    if labelled.season.nunique() < 2:
        raise ValueError("Insufficient verified MLS player seasons with observed valuations")
    for field in ["feature_cutoff", "valuation_date"]:
        labelled[field] = labelled[field].dt.strftime("%Y-%m-%d")
    common = {
        "kind": "observed", "source_url": STATS_PAGE, "competition_id": COMPETITION_ID,
        "season_index": receipt(season_path, SEASONS_URL, season_data), "season_sources": sources,
        "profiles": profile_source, "match_validation_source": match_meta["source"],
        "match_validation_sha256": digest((DATA / "mls_matches.csv").read_bytes()),
        "stat_fields": FIELD_MAP,
    }
    valuation_cols = ["player_id", "mls_player_id", "player", "team", "season", "position", *BASIC,
                      "feature_cutoff", "valuation_date", "market_value_eur_m"]
    valuation_seasons = sorted(labelled.season.unique())
    valuation = labelled[valuation_cols].sort_values(["season", "player_id"])
    write_dataset("mls", "players", valuation, {
        **common, "data_sha256": digest(valuation.to_csv(index=False).encode()), "source": "Official MLS player statistics and profiles + Transfermarkt via dcaribou",
        "valuation_source_url": SOURCE_URL, "valuation_inputs": [profiles_input, valuation_input],
        "features": BASIC, "seasons": valuation_seasons,
        "identity_matching": "Exact birth date, normalized official profile or season name, and observed Transfermarkt valuation club matching an MLS appearance club within season or 90 days thereafter. Ambiguous crosswalks excluded; both source IDs retained.",
        "target": "First recorded market valuation within 90 days after final regular-season match, requiring a positive value",
        "linkage_coverage": linkage, "valuation_last_source_date": str(values.valuation_date.max().date()),
        "note": f"Observed MLS regular-season {valuation_seasons[0]}–{valuation_seasons[-1]} player statistics and date-aligned market valuations. Values are estimates. Ages at regular-season cutoff, first assists only. Historical club shown is the club with most minutes. Player positions come from the primary-club profile; its history entries are not dated. Players without verified identities or dated targets are excluded.",
    })
    scout = observed[observed.season == observed.season.max()].copy()
    scout_cols = ["mls_player_id", "player", "team", "season", "position", "age", "minutes", *STYLE]
    scout = scout[scout_cols].sort_values("player")
    write_dataset("mls", "scouting", scout, {
        **common, "data_sha256": digest(scout.to_csv(index=False).encode()), "source": "Official MLS player statistics and player profiles",
        "features": STYLE, "seasons": sorted(scout.season.unique()), "scope": "advanced",
        "note": "Observed MLS regular-season statistics. First assists, shot assists, completed passes, clearances and aerial duels won use the league's own definitions. Birth date and the unambiguous position for the primary MLS club are from official player profiles; profile history entries are not dated. Multiple clubs combined, primary club shown. Profiles with missing or ambiguous identity/position are excluded.",
    })


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true", help="Download uncached official and audited inputs")
    parser.add_argument("--refresh", action="store_true", help="Refetch official season index/statistics, reusing profile cache")
    args = parser.parse_args()
    build(args.download, args.refresh)
