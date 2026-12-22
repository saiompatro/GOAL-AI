"""Focused regressions for the observed European archive enrichment."""
import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from projects.enrich_european_matches import fill_observed
from projects.refresh_data import parse_ucl


class EuropeanEnrichmentTests(unittest.TestCase):
    def test_matching_stats_fill_only_missing_recorded_cells(self):
        installed = pd.DataFrame([
            dict(date="2025-10-01", season="2025-26", home_team="Arsenal", away_team="Chelsea",
                 home_score=2, away_score=1, neutral=0, home_shots=12, away_shots=None),
            dict(date="2025-10-02", season="2025-26", home_team="Chelsea", away_team="Arsenal",
                 home_score=0, away_score=1, neutral=0, home_shots=None, away_shots=None),
        ])
        archive = installed.copy()
        archive.loc[0, ["home_shots", "away_shots"]] = [10, 5]
        archive.loc[1, ["home_score", "home_shots", "away_shots"]] = [1, 8, 9]
        archive["home_possession"] = [60.0, 55.0]
        archive["away_possession"] = [40.0, 45.0]
        enriched, added, conflicts, matches = fill_observed("premier-league", installed, archive)
        self.assertEqual(matches, 1)
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(enriched.iloc[0].home_shots, 12)
        self.assertEqual(enriched.iloc[0].away_shots, 5)
        self.assertEqual(enriched.iloc[0].home_possession, 60.0)
        self.assertTrue(pd.isna(enriched.iloc[1].home_shots))
        self.assertTrue(pd.isna(enriched.iloc[1].home_possession))
        self.assertEqual(enriched.iloc[1].home_score, 0)
        self.assertEqual(added["away_shots"], {"2025-26": 1})

    def test_ucl_known_extra_time_omissions_correct_regulation_targets(self):
        text = """# Matches 2
▪ Knockout round playoffs
Wed Feb 19 2025
           PSV (NED) v Juventus FC (ITA) 3-1 (0-0)
▪ Semifinals
Tue May 6 2025
    21:00  FC Internazionale Milano (ITA) v FC Barcelona (ESP) 4-3 (2-0)
"""
        rows = parse_ucl(text, 2024)
        self.assertEqual([(row["home_score"], row["away_score"]) for row in rows], [(2, 1), (3, 3)])
        already_corrected = text.replace("3-1 (0-0)", "2-1 (0-0)").replace("4-3 (2-0)", "3-3 (2-0)")
        self.assertEqual(parse_ucl(already_corrected, 2024), rows)


if __name__ == "__main__":
    unittest.main()
