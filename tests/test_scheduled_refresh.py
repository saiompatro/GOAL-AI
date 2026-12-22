"""Scheduled refreshes preserve the last valid snapshot and avoid timestamp-only changes."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from projects import competitions as db, scheduled_refresh


class ScheduledRefreshTests(unittest.TestCase):
    def test_unchanged_fixture_data_does_not_trigger_publication(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(db, "DATA", Path(directory)):
            path = Path(directory) / "premier_league_fixtures.json"
            original = {"retrieved_at": "before", "matches": [{"id": 1}]}
            path.write_text(json.dumps(original))

            def fetch():
                path.write_text(json.dumps({**original, "retrieved_at": "after"}))

            self.assertEqual(scheduled_refresh.refresh_snapshot("premier-league", "fixtures", fetch), "unchanged")
            self.assertEqual(json.loads(path.read_text()), original)

    def test_changed_csv_is_kept_and_failed_update_is_rolled_back(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(db, "DATA", Path(directory)):
            path = Path(directory) / "premier_league_matches.csv"
            metadata = path.with_suffix(".json")
            path.write_text("score\n1\n")
            metadata.write_text('{"retrieved_at":"before"}')

            def refresh():
                path.write_text("score\n1\n2\n")
                metadata.write_text('{"retrieved_at":"after"}')

            self.assertEqual(scheduled_refresh.refresh_snapshot("premier-league", "matches", refresh), "updated")
            self.assertEqual(path.read_text(), "score\n1\n2\n")
            self.assertEqual(json.loads(metadata.read_text())["retrieved_at"], "after")

            def failed_refresh():
                path.write_text("incomplete\n")
                raise ValueError("Provider returned incomplete observations")

            self.assertEqual(scheduled_refresh.refresh_snapshot("premier-league", "matches", failed_refresh), "failed")
            self.assertEqual(path.read_text(), "score\n1\n2\n")
            self.assertEqual(json.loads(metadata.read_text())["retrieved_at"], "after")


if __name__ == "__main__":
    unittest.main()
