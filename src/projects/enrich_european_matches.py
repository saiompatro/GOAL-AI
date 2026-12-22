"""Extend European match history and observed team statistics from 11footy.

The pinned archive is attributed CC BY-NC 4.0. Verify its publisher's SHA256
before parsing, and corroborate the added 2020-21 results against the existing
repositories' historical providers. Populated statistics are retained; two
UEFA-verified regulation-score corrections are applied explicitly. Unknown
or unverified statistics remain missing.
"""
import argparse
import hashlib
from io import BytesIO
from pathlib import Path
import sys
from tempfile import gettempdir
import zipfile

import pandas as pd
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from projects.competitions import config
from projects.refresh_data import _existing_matches, parse_ucl, write_dataset
from projects.ucl_score_corrections import correction_metadata, regulation_score

RELEASE = "11footy-2026-11-10"
BASE = f"https://github.com/fm-devlab/11footy-dataset/releases/download/{RELEASE}"
LABEL = "11footy"
ARCHIVES = {
    "premier-league": "england.premier-league",
    "la-liga": "spain.la-liga",
    "serie-a": "italy.serie-a",
    "bundesliga": "germany.bundesliga",
    "ligue-1": "france.ligue-1",
    "champions-league": "european-cups.champions-league",
}
HISTORY_SEASON = "2020-21"
KEY = ["date", "season", "home_team", "away_team"]
SCORES = ["home_score", "away_score"]
STATISTICS = ["home_shots", "away_shots", "home_possession", "away_possession"]
# Exact source identities with explicit competition-specific spelling differences.
DOMESTIC_NAMES = {
    "premier-league": {"Spurs": "Tottenham", "Nottm Forest": "Nott'm Forest", "Sheffield Utd": "Sheffield United", "Norwich City": "Norwich"},
    "la-liga": {"Athletic": "Ath Bilbao", "Atlético": "Ath Madrid", "Rayo": "Vallecano", "Real Sociedad": "Sociedad",
                "Celta Vigo": "Celta", "Espanyol": "Espanol", "Alavés": "Alaves", "Deportivo": "La Coruna", "Málaga": "Malaga",
                "Racing": "Santander", "Cádiz": "Cadiz", "Almería": "Almeria", "Leganés": "Leganes", "Real Oviedo": "Oviedo"},
    "serie-a": {"AS Roma": "Roma"},
    "bundesliga": {"Bayern": "Bayern Munich", "Gladbach": "M'gladbach", "Bremen": "Werder Bremen", "Cologne": "FC Koln",
                   "St. Pauli": "St Pauli", "Schalke": "Schalke 04", "Frankfurt": "Ein Frankfurt", "Greuther Fürth": "Greuther Furth"},
    "ligue-1": {"PSG": "Paris SG", "St. Étienne": "St Etienne", "Le Havre AC": "Le Havre", "AC Ajaccio": "Ajaccio",
                "Dijon FCO": "Dijon", "Clermont Foot": "Clermont"},
}
# UCL archive names and historical OpenFootball variants map to the existing workspace identity.
UCL_NAMES = {
    "Bayer Leverkusen": "Bayer 04 Leverkusen", "Bayern Munich": "FC Bayern München",
    "Bor. Mönchengladbach": "Borussia Mönchengladbach", "FK Qarabag": "Qarabağ Ağdam FK", "Slovan Bratislava": "ŠK Slovan Bratislava",
    "Sheriff Tiraspol": "FC Sheriff", "Dinamo Zagreb": "GNK Dinamo Zagreb", "Sparta Prague": "AC Sparta Praha",
    "Celtic": "Celtic FC", "RB Salzburg": "FC Red Bull Salzburg", "Zenit St Petersburg": "Zenit St. Petersburg", "F.C. København": "FC København",
    "Lille": "Lille OSC", "Arsenal": "Arsenal FC", "Napoli": "SSC Napoli", "Galatasaray": "Galatasaray SK",
    "Olympiacos": "PAE Olympiakos SFP", "Olympiakos Piraeus": "PAE Olympiakos SFP", "Atlético Madrid": "Club Atlético de Madrid",
    "Real Madrid": "Real Madrid CF", "AS Monaco": "AS Monaco FC", "Liverpool": "Liverpool FC", "Juventus": "Juventus FC",
    "Benfica": "SL Benfica", "Sport Lisboa e Benfica": "SL Benfica", "Barcelona": "FC Barcelona", "Chelsea": "Chelsea FC",
    "Manchester City": "Manchester City FC", "Ajax Amsterdam": "AFC Ajax", "Paris Saint-Germain": "Paris Saint-Germain FC",
    "Shakhtar Donetsk": "FK Shakhtar Donetsk", "Sporting CP": "Sporting Clube de Portugal", "Club Brugge": "Club Brugge KV",
    "Young Boys": "BSC Young Boys", "Lazio": "SS Lazio", "Lazio Roma": "SS Lazio", "Manchester United": "Manchester United FC",
    "Sevilla": "Sevilla FC", "PSV Eindhoven": "PSV", "Dynamo Kyiv": "FK Dynamo Kyiv", "Red Star Belgrade": "FK Crvena Zvezda",
    "Ferencvaros": "Ferencvárosi TC", "Villarreal": "Villarreal CF", "Tottenham Hotspur": "Tottenham Hotspur FC",
    "Slavia Prague": "SK Slavia Praha", "Internazionale": "FC Internazionale Milano", "Inter": "FC Internazionale Milano",
    "Lokomotiv Moscow": "Lokomotiv Moskva", "Krasnodar": "FK Krasnodar", "LASK Linz": "LASK", "Atalanta": "Atalanta BC",
    "Marseille": "Olympique de Marseille", "Olympique Marseille": "Olympique de Marseille", "Rangers": "Rangers FC",
    "Newcastle United": "Newcastle United FC", "Antwerp": "Royal Antwerp FC", "Braga": "Sporting Clube de Braga",
    "Lens": "Racing Club de Lens", "Real Sociedad": "Real Sociedad de Fútbol", "Aston Villa": "Aston Villa FC",
    "Bologna": "Bologna FC 1909", "Girona": "Girona FC", "Brest": "Stade Brestois 29", "Union St.-Gilloise": "Royale Union Saint-Gilloise",
    "Pafos": "Paphos FC", "Bodø/Glimt": "FK Bodø/Glimt", "Kairat Almaty": "FK Kairat", "Como": "Como 1907",
}
UCL_MAIN = {"group stage", "league phase", "round of 16", "quarterfinals", "quarter-finals", "semifinals", "semi-finals", "knockout round playoffs", "final"}


def download(url):
    response = requests.get(url, timeout=120)
    response.raise_for_status()
    return response.content


def digest(content):
    return hashlib.sha256(content).hexdigest()


def load_archive(slug, checksums):
    filename = ARCHIVES[slug] + ".csv.zip"
    url = f"{BASE}/{filename}"
    checksum = checksums[filename]
    # Cache outside the repository. Every read verifies the release checksum.
    path = Path(gettempdir()) / "goal_ai_11footy" / filename
    content = path.read_bytes() if path.exists() else b""
    if digest(content) != checksum:
        content = download(url)
        if digest(content) != checksum:
            raise ValueError(f"SHA256 mismatch for {url}")
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(content)
    with zipfile.ZipFile(BytesIO(content)) as archive:
        tables = {name: pd.read_csv(archive.open(name + ".csv")) for name in
                  ("matches", "seasons", "teams", "match_team_statistics", "format_version")}
    if tables["format_version"].iloc[0]["dataset"] != LABEL:
        raise ValueError("Unexpected dataset identity")
    return tables, url, checksum


def archive_matches(slug, tables):
    is_ucl = slug == "champions-league"
    matches = tables["matches"].merge(tables["seasons"][["season_id", "name"]], on="season_id", validate="many_to_one")
    eligible = matches.stage.isin(UCL_MAIN) if is_ucl else matches.stage.isna()
    matches = matches[eligible & matches.status.eq("played") & matches.name.ge(HISTORY_SEASON)].copy()
    teams = tables["teams"].set_index("team_id")
    source_names = teams.name if is_ucl else teams.short_name
    names = source_names.replace(UCL_NAMES if is_ucl else DOMESTIC_NAMES[slug])
    matches["home_team"] = matches.home_team_id.map(names)
    matches["away_team"] = matches.away_team_id.map(names)
    matches = matches.rename(columns={"local_date": "date", "name": "season", "neutral_venue": "neutral"})
    extra_time = matches.extra_time_played.eq(1)
    for side in ("home", "away"):
        matches[f"{side}_score"] = matches[f"{side}_goals"].mask(extra_time, matches[f"{side}_goals_regular_time"])
    stats = tables["match_team_statistics"]
    stats = stats[stats.match_id.isin(matches.match_id)]
    feed = stats[stats.layer.eq("feed")].copy()
    # Per archive documentation, the entire feed row is unknown if neither team has recorded fouls or corners.
    uncounted = feed.groupby("match_id")[["corners", "fouls"]].sum(min_count=2).eq(0).all(axis=1)
    feed = feed[~feed.match_id.isin(uncounted[uncounted].index)]
    report = stats[stats.layer.eq("report")]
    for side in ("home", "away"):
        side_keys = ["match_id", f"{side}_team_id"]
        side_report = report.rename(columns={"team_id": side_keys[1], "shots": f"{side}_report_shots"})
        side_feed = feed.rename(columns={"team_id": side_keys[1], "shots": f"{side}_feed_shots", "possession_percent": f"{side}_possession"})
        matches = matches.merge(side_report[side_keys + [f"{side}_report_shots"]], on=side_keys, how="left", validate="one_to_one")
        matches = matches.merge(side_feed[side_keys + [f"{side}_feed_shots", f"{side}_possession"]], on=side_keys, how="left", validate="one_to_one")
        matches[f"{side}_shots"] = matches[f"{side}_report_shots"].combine_first(matches[f"{side}_feed_shots"])
    # Team possession must be observed on both sides and sum to approximately 100%.
    valid_possession = matches.home_possession.between(0, 100) & matches.away_possession.between(0, 100) & (matches.home_possession + matches.away_possession).between(99, 101)
    matches.loc[~valid_possession, ["home_possession", "away_possession"]] = float("nan")
    # Team statistics over 120 minutes cannot be used as 90-minute statistics.
    matches.loc[matches.extra_time_played.eq(1), STATISTICS] = float("nan")
    if matches[KEY + SCORES + ["neutral"]].isna().any().any() or matches.duplicated(KEY).any():
        raise ValueError(f"Incomplete or duplicate match identity/score in {slug} archive")
    if (matches[SCORES] < 0).any().any() or (matches[["home_shots", "away_shots"]] < 0).any().any():
        raise ValueError(f"Invalid negative counts in {slug} archive")
    return matches[KEY + SCORES + ["neutral", "match_id"] + STATISTICS]


def reference_history(slug):
    if slug == "champions-league":
        url = "https://raw.githubusercontent.com/openfootball/champions-league/master/2020-21/cl.txt"
        content = download(url)
        reference = pd.DataFrame(parse_ucl(content.decode("utf-8"), 2020))
        reference[["home_team", "away_team"]] = reference[["home_team", "away_team"]].replace(UCL_NAMES)
    else:
        url = f"https://www.football-data.co.uk/mmz4281/2021/{config(slug)['csv']}.csv"
        content = download(url)
        reference = pd.read_csv(BytesIO(content), encoding="latin-1").rename(columns={"HomeTeam": "home_team", "AwayTeam": "away_team", "FTHG": "home_score", "FTAG": "away_score"})
        reference["date"] = pd.to_datetime(reference.Date, dayfirst=True, format="mixed").dt.strftime("%Y-%m-%d")
        reference["season"] = HISTORY_SEASON
    return reference[KEY + SCORES], url, digest(content)


def fill_observed(slug, installed, archive):
    """Fill only missing values after an exact fixture and regulation-score join."""
    original_columns = installed.columns.tolist()
    installed = installed.reindex(columns=list(dict.fromkeys(original_columns + STATISTICS)))
    lookup = installed[KEY + SCORES].copy()
    if slug == "champions-league":
        lookup[["home_team", "away_team"]] = lookup[["home_team", "away_team"]].replace(UCL_NAMES)
    lookup["installed_index"] = lookup.index
    joined = lookup.merge(archive, on=KEY, suffixes=("_old", ""), validate="one_to_one")
    same_score = joined.home_score_old.eq(joined.home_score) & joined.away_score_old.eq(joined.away_score)
    conflicts = joined[~same_score][KEY + ["home_score_old", "away_score_old", *SCORES]].to_dict("records")
    verified = joined[same_score].set_index("installed_index")
    additions = {}
    for col in STATISTICS:
        eligible = verified[col].dropna()
        filling = eligible[installed.loc[eligible.index, col].isna()]
        installed.loc[filling.index, col] = filling
        additions[col] = installed.loc[filling.index].groupby("season").size().to_dict()
    return installed, additions, conflicts, len(verified)


def enrich(slug, checksums):
    installed, metadata = _existing_matches(slug)
    tables, url, sha256 = load_archive(slug, checksums)
    archive = archive_matches(slug, tables)
    reference, reference_url, reference_hash = reference_history(slug)
    historical = archive[archive.season.eq(HISTORY_SEASON)].merge(reference, on=KEY, suffixes=("", "_ref"), validate="one_to_one")
    if len(historical) != len(reference) or len(historical) != archive.season.eq(HISTORY_SEASON).sum():
        raise ValueError(f"{slug}: 2020-21 identity/date cross-check failed ({len(historical)} of {len(reference)} matched)")
    if any(not historical[col].eq(historical[f"{col}_ref"]).all() for col in SCORES):
        raise ValueError(f"{slug}: 2020-21 reference score mismatch")
    corrected = 0
    if slug == "champions-league":
        for correction in correction_metadata():
            mask = installed.date.eq(correction["date"]) & installed.home_team.eq(correction["home_team"]) & installed.away_team.eq(correction["away_team"])
            if mask.sum() != 1:
                continue
            row = installed.loc[mask].iloc[0]
            before = (row.home_score, row.away_score)
            after = regulation_score(row.date, row.home_team, row.away_team, *before)
            if before == after:
                continue
            corroborated = archive[archive.date.eq(row.date) & archive.home_team.eq(row.home_team) & archive.away_team.eq(row.away_team)]
            if len(corroborated) != 1 or tuple(corroborated.iloc[0][SCORES]) != after:
                raise ValueError(f"Unable to corroborate UEFA correction on {row.date}")
            installed.loc[mask, SCORES] = after
            corrected += 1
    installed, additions, conflicts, verified_count = fill_observed(slug, installed, archive)
    new = archive[archive.season.eq(HISTORY_SEASON) & ~archive.season.isin(installed.season.unique())]
    new = new.drop(columns="match_id")
    if new.empty and not any(additions.values()) and not corrected:
        print(f"{slug}: enrichment already present; {len(conflicts)} conflicting source scores skipped")
        return
    output = pd.concat([installed, new], ignore_index=True).sort_values(["date", "home_team", "away_team"])
    for col in SCORES + ["neutral", "home_shots", "away_shots"]:
        output[col] = output[col].astype("Int64")
    if output.duplicated(KEY).any():
        raise ValueError(f"{slug}: duplicate fixture after enrichment")
    sources = metadata.get("season_sources", {})
    touched = set(new.season.unique()) | {season for counts in additions.values() for season in counts}
    for season in touched:
        sources[season] = " + ".join(dict.fromkeys(filter(None, [*sources.get(season, "").split(" + "), LABEL])))
    if slug == "champions-league" and "2024-25" in set(output.season):
        metadata["score_corrections"] = correction_metadata()
        metadata["urls"] = list(dict.fromkeys([*metadata.get("urls", []), *(item["source_url"] for item in metadata["score_corrections"])]))
        sources["2024-25"] = " + ".join(dict.fromkeys([*sources.get("2024-25", "").split(" + "), "UEFA official match report"]))
    providers = sorted({part for label in sources.values() for part in label.split(" + ")})
    metadata.update(source=" + ".join(providers), season_sources=sources,
                    note="11footy data adapted under CC BY-NC 4.0; missing shot counts and possession remain empty. Current Champions League results cover the league phase only.",
                    urls=list(dict.fromkeys([*metadata.get("urls", []), url, reference_url])),
                    latest_match=output.date.max())
    prior = metadata.get("european_enrichment", {})
    cumulative = {col: dict(prior.get("filled_existing_cells_by_season", {}).get(col, {})) for col in STATISTICS}
    for col, counts in additions.items():
        for season, count in counts.items():
            cumulative[col][season] = cumulative[col].get(season, 0) + count
    metadata["european_enrichment"] = {
        "source": LABEL,
        "source_url": "https://github.com/fm-devlab/11footy-dataset",
        "release": RELEASE, "archive_url": url, "archive_sha256": sha256,
        "checksum_url": f"{BASE}/SHA256SUMS", "license": "CC BY-NC 4.0 (credit 11footy)",
        "license_url": f"{BASE}/LICENSE",
        "reference_2020_21_url": reference_url, "reference_sha256": reference_hash,
        "new_season": HISTORY_SEASON, "reference_verified_results": len(historical),
        "new_matches": len(new) or prior.get("new_matches", 0), "filled_existing_cells_by_season": cumulative,
        "new_match_stat_counts": {col: int(new[col].notna().sum()) for col in STATISTICS} if len(new) else prior.get("new_match_stat_counts", {}),
        "verified_overlapping_matches": verified_count, "skipped_conflicting_scores": conflicts,
        "field_sources": {"home_shots": "11footy official-report layer where available, otherwise live-feed layer", "away_shots": "same as home_shots",
                          "home_possession": "11footy live-feed layer, percentage", "away_possession": "same as home_possession"},
        "notes": "Existing populated facts are retained except UEFA-verified 90-minute score corrections. All added 2020-21 results agree by fixture, date and regulation score with the reference. Existing match statistics are joined on exact fixture, date and score. Extra-time statistics and unrecorded/suspect fields remain empty."
    }
    write_dataset(slug, "matches", output, metadata)
    print(f"{slug}: {len(new)} new matches; {sum(sum(c.values()) for c in additions.values())} existing cells filled; {corrected} regulation scores corrected; {len(conflicts)} conflicting source scores skipped")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("competition", choices=["all", *ARCHIVES], default="all", nargs="?")
    args = parser.parse_args()
    checksums = {filename: sha256 for sha256, filename in (line.split() for line in download(f"{BASE}/SHA256SUMS").decode().splitlines())}
    for slug in ARCHIVES if args.competition == "all" else [args.competition]:
        enrich(slug, checksums)


if __name__ == "__main__":
    main()
