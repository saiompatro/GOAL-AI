"""Offline checks of the installed MLS snapshots and conservative player joins."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from projects.competitions import DATA
from projects.mls_players import STYLE, normalize, valuation_rows


class MLSPlayerTests(unittest.TestCase):
    def test_installed_player_snapshot_provenance(self):
        path = DATA / "mls_players.csv"
        players = pd.read_csv(path)
        metadata = json.loads(path.with_suffix(".json").read_text())
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), metadata["data_sha256"])
        self.assertEqual(metadata["kind"], "observed")
        self.assertEqual(players.groupby("season").size().to_dict(),
                         {2021: 405, 2022: 442, 2023: 440, 2024: 487, 2025: 599})
        self.assertFalse(players.isna().any().any())
        self.assertFalse(players.duplicated(["player_id", "season"]).any())
        self.assertFalse(players.duplicated(["mls_player_id", "season"]).any())
        self.assertTrue(players.market_value_eur_m.gt(0).all())
        delta = pd.to_datetime(players.valuation_date) - pd.to_datetime(players.feature_cutoff)
        self.assertTrue(delta.dt.days.between(1, 90).all())
        self.assertEqual(metadata["linkage_coverage"]["2026"]["rows_with_dated_target"], 0)
        messi = players[(players.mls_player_id == "MLS-OBJ-000396") & (players.season == 2025)].iloc[0]
        self.assertEqual((messi.player_id, messi.minutes, messi.goals, messi.assists), (28003, 2420, 29, 16))
        self.assertEqual((messi.valuation_date, messi.market_value_eur_m), ("2025-12-11", 15.0))

    def test_independent_scouting_snapshot(self):
        path = DATA / "mls_scouting.csv"
        scouting = pd.read_csv(path)
        metadata = json.loads(path.with_suffix(".json").read_text())
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), metadata["data_sha256"])
        self.assertEqual(metadata["features"], STYLE)
        self.assertEqual(len(scouting), 781)
        self.assertEqual(set(scouting.season), {2026})
        self.assertEqual(len(scouting[(scouting.position != "GK") & (scouting.minutes >= 270)]), 570)
        self.assertFalse(scouting.isna().any().any())
        self.assertTrue(scouting[STYLE].ge(0).all().all())
        self.assertFalse(scouting.mls_player_id.duplicated().any())
        self.assertFalse(scouting.player.duplicated().any())
        messi = scouting[scouting.mls_player_id == "MLS-OBJ-000396"].iloc[0]
        self.assertEqual((messi.minutes, messi.goals, messi.assists, messi.shots), (2664, 26, 12, 183))
        self.assertEqual((messi.shot_assists, messi.passes_completed), (73, 1051))

    def test_crosswalk_requires_name_birth_date_and_dated_club(self):
        # Two real historical player identities are used as small test fixtures.
        profiles = pd.DataFrame([
            [28003, "Lionel Messi", "Lionel", "Messi", "1987-06-24"],
            [50201, "Christian Benteke", "Christian", "Benteke", "1990-12-03"],
        ], columns=["player_id", "name", "first_name", "last_name", "date_of_birth"])
        values = pd.DataFrame([
            [28003, "2025-06-05", 18.0, "Inter Miami CF"],
            [28003, "2025-12-11", 15.0, "Inter Miami CF"],
            [50201, "2022-11-08", 3.0, "D.C. United"],
        ], columns=["player_id", "valuation_date", "market_value_eur_m", "current_club_name"])
        values["valuation_date"] = pd.to_datetime(values.valuation_date)
        stats = pd.DataFrame([
            ["MLS-OBJ-000396", "Lionel Messi", "2025", "1987-06-24", "2025-10-19", {"MIA"}, {normalize("Lionel Messi")}],
            ["MLS-OBJ-00007H", "Christian Benteke", "2022", "1990-12-03", "2022-10-09", {"DC"}, {normalize("Christian Benteke")}],
        ], columns=["mls_player_id", "player", "season", "birth_date", "feature_cutoff", "club_codes", "aliases"])
        for field in ["birth_date", "feature_cutoff"]:
            stats[field] = pd.to_datetime(stats[field])
        with tempfile.TemporaryDirectory() as temp:
            file = Path(temp) / "profiles.csv"
            profiles.to_csv(file, index=False)
            result, _ = valuation_rows(stats, file, values)
            self.assertEqual(set(result.player_id), {28003, 50201})
            # Alter one join key at a time. Inconsistent records must disappear
            # from the returned training rows without affecting a valid identity.
            for field, invalid in [
                ("birth_date", pd.Timestamp("1987-06-25")),
                ("club_codes", {"LAFC"}),
                ("aliases", {normalize("Different player")}),
            ]:
                with self.subTest(field=field):
                    altered = stats.copy()
                    altered.at[0, field] = invalid
                    remaining, _ = valuation_rows(altered, file, values)
                    self.assertEqual(list(remaining.player_id), [50201])


if __name__ == "__main__":
    unittest.main()
