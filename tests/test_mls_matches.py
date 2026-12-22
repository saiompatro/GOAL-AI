"""Regression tests for the MLS ingestion path and installed provider snapshots."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from projects import mls_matches


class MlsMatchSourceTests(unittest.TestCase):
    def test_installed_match_snapshot_has_provenance_and_complete_seasons(self):
        path = mls_matches.DATA / "mls_matches.csv"
        matches = pd.read_csv(path, dtype={"season": str})
        meta = json.loads(path.with_suffix(".json").read_text())
        expected = {"2021": 459, "2022": 476, "2023": 493, "2024": 493, "2025": 510, "2026": 510}
        counts = matches.season.value_counts().to_dict()
        self.assertEqual({season: counts.get(season) for season in expected}, expected)
        self.assertEqual(meta["csv_sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
        self.assertTrue(matches.match_id.is_unique)
        self.assertTrue(matches.match_id.str.startswith("MLS-MAT-").all())
        self.assertEqual(30, len(set(matches.loc[matches.season == "2026", "home_team_id"])))
        shot_rows = matches[matches.home_shots.notna()]
        self.assertGreaterEqual(len(shot_rows[shot_rows.season.isin(expected)]), 2929)
        self.assertTrue(matches.home_shots.isna().eq(matches.away_shots.isna()).all())
        self.assertTrue(shot_rows.asa_game_id.is_unique)
        self.assertTrue(shot_rows.shot_source.eq(mls_matches.ASA_LABEL).all())
        self.assertTrue(matches.loc[matches.home_shots.isna(), "asa_game_id"].isna().all())
        self.assertEqual(meta["shot_source"]["license"], "CC BY-SA 4.0")
        for season, count in counts.items():
            spec = meta["season_provenance"][season]
            self.assertEqual(spec["completed_matches"], count)
            shot_spec = spec["shot_provenance"]
            self.assertEqual(shot_spec["matches_with_observed_shots"] + shot_spec["matches_without_shots"], count)
            for receipt in (meta["season_index_request"], *spec["schedule_requests"],
                            spec["standings_request"], shot_spec["team_request"],
                            shot_spec["games_request"], shot_spec["shots_request"]):
                self.assertRegex(receipt["sha256"], r"^[0-9a-f]{64}$")
                self.assertTrue(receipt["url"].startswith("https://"))
                self.assertTrue(receipt["retrieved_at"])

    @staticmethod
    def provider_match(**changes):
        match = {
            "match_id": "MLS-MAT-0009B4", "match_status": "finalWhistle",
            "planned_kickoff_time": "2026-02-21T21:45:00Z",
            "home_team_name": "FC Cincinnati", "away_team_name": "Atlanta United",
            "home_team_id": "MLS-CLU-000007", "away_team_id": "MLS-CLU-00000A",
            "season": 2026, "home_team_goals": 2, "away_team_goals": 0,
            "result": "2:0", "neutral_venue": False,
        }
        match.update(changes)
        return match

    def test_result_parser_excludes_unplayed_and_rejects_invalid_scores(self):
        rows = mls_matches.parse_results([
            self.provider_match(), self.provider_match(match_status="scheduled", result="0:0")])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["home_score"], 2)
        self.assertIsNone(rows[0]["home_shots"])
        with self.assertRaisesRegex(ValueError, "disagree"):
            mls_matches.parse_results([self.provider_match(result="3:0")])
        with self.assertRaisesRegex(ValueError, "Invalid final scores"):
            mls_matches.parse_results([self.provider_match(home_team_goals=-1, result="-1:0")])

    def test_shot_join_requires_same_score_and_two_agreeing_team_lines(self):
        row = mls_matches.parse_results([self.provider_match()])[0]
        game = {
            "game_id": "ASA-game", "knockout_game": False, "status": "FullTime", "season_name": "2026",
            "date_time_utc": "2026-02-21 21:45:00 UTC", "home_team_id": "home", "away_team_id": "away",
            "home_score": 2, "away_score": 0,
        }
        names = {"home": "FC Cincinnati", "away": "Atlanta United"}
        lines = [{"game_id": "ASA-game", "team_id": "home", "shots_for": 12, "shots_against": 6},
                 {"game_id": "ASA-game", "team_id": "away", "shots_for": 6, "shots_against": 12}]
        with patch.object(mls_matches, "_download", side_effect=[([game], {}), (lines, {})]):
            spec = mls_matches.enrich_shots(2026, [row], names, {})
        self.assertEqual(spec["matches_with_observed_shots"], 1)
        self.assertEqual((row["home_shots"], row["away_shots"]), (12, 6))

        row = mls_matches.parse_results([self.provider_match()])[0]
        with patch.object(mls_matches, "_download", side_effect=[([dict(game, home_score=1)], {}), (lines, {})]):
            spec = mls_matches.enrich_shots(2026, [row], names, {})
        self.assertEqual(spec["matches_without_shots"], 1)
        self.assertIsNone(row["home_shots"])
        lines[1]["shots_against"] = 9
        with patch.object(mls_matches, "_download", side_effect=[([game], {}), (lines, {})]):
            with self.assertRaisesRegex(ValueError, "Inconsistent ASA shot lines"):
                mls_matches.enrich_shots(2026, [row], names, {})

    def test_2027_sprint_schedule_is_confirmed_and_deduplicated(self):
        snapshot = json.loads((mls_matches.DATA / "mls_fixtures.json").read_text())
        self.assertEqual(snapshot["season"], "2027")
        ids = [fixture["id"] for fixture in snapshot["matches"]]
        self.assertLessEqual(len(ids) + snapshot["unconfirmed_schedule_rows"], snapshot["source_schedule_rows"])
        self.assertEqual(len(set(ids)), len(ids))
        for fixture in snapshot["matches"]:
            self.assertEqual(fixture["status"], "SCHEDULED")
            self.assertTrue(fixture["utcDate"].startswith("2027-"))
            self.assertTrue(fixture["homeTeam"]["id"].startswith("MLS-CLU-"))
            self.assertTrue(fixture["awayTeam"]["id"].startswith("MLS-CLU-"))

    def test_closed_year_refresh_preserves_installed_future_schedule(self):
        fixture_date = (pd.Timestamp.now(tz="UTC") + pd.Timedelta(days=90)).isoformat()
        fixture = {"season": "2027", "matches": [{"utcDate": fixture_date}]}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "mls_fixtures.json"
            path.write_text(json.dumps(fixture))
            with patch.object(mls_matches, "DATA", Path(directory)), \
                 patch.object(mls_matches, "_seasons", return_value=({2026: "2026-id", 2027: "2027-id"}, {})), \
                 patch.object(mls_matches, "fetch_season", return_value=([self.provider_match()], [])):
                mls_matches.refresh_fixtures(2026)
            self.assertEqual(json.loads(path.read_text()), fixture)


if __name__ == "__main__":
    unittest.main()
