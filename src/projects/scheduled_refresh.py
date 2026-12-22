"""Collect competition snapshots in a short-lived job before model training."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from projects import competitions as db, refresh_data


def refresh_snapshot(slug, kind, fetch):
    """Keep the installed snapshot if the provider fails or its observations are unchanged."""
    base = db.DATA / f"{db.config(slug)['key']}_{kind}"
    metadata = base.with_suffix(".json")
    data = metadata if kind == "fixtures" else base.with_suffix(".csv")
    paths = {data, metadata}
    before = {path: path.read_bytes() if path.exists() else None for path in paths}

    def restore():
        for path, contents in before.items():
            if contents is None:
                path.unlink(missing_ok=True)
            elif not path.exists() or path.read_bytes() != contents:
                path.write_bytes(contents)

    try:
        fetch()
        current = data.read_bytes()
        # Fixture metadata includes fresh request receipts even if the schedule is unchanged.
        if kind == "fixtures" and before[data] is not None:
            unchanged = json.loads(current)["matches"] == json.loads(before[data])["matches"]
        else:
            unchanged = current == before[data]
        if unchanged and before[metadata] is not None:
            restore()
            print(f"{slug} {kind}: unchanged", flush=True)
            return "unchanged"
        if not metadata.exists():
            raise ValueError("Provider did not write snapshot provenance")
    except Exception as error:
        restore()
        print(f"{slug} {kind}: refresh failed; preserved installed snapshot ({error})", file=sys.stderr, flush=True)
        return "failed"
    print(f"{slug} {kind}: updated", flush=True)
    return "updated"


def collect(competitions, today):
    """Use the current European season and MLS calendar-year schedule."""
    european_year = today.year if today.month >= 7 else today.year - 1
    results = []
    for slug in competitions:
        year = today.year if slug == "mls" else european_year
        if slug == "mls" and year > 2027:
            # The MLS provider currently supports calendar seasons through the 2027 Sprint Season.
            print("MLS: split-year season support needs updating; preserving installed snapshots.", flush=True)
            continue
        results.append(refresh_snapshot(slug, "matches", lambda: refresh_data.refresh_open_matchday(slug, year)))
        fixture_year = year
        if slug == "mls":
            path = db.DATA / "mls_fixtures.json"
            if path.exists():
                fixture_year = max(year, int(json.loads(path.read_text())["season"]))
        results.append(refresh_snapshot(slug, "fixtures", lambda: refresh_data.fetch_fixtures(slug, fixture_year)))
        if slug == "premier-league":
            results.append(refresh_snapshot(slug, "availability", lambda: refresh_data.fetch_availability(slug, year)))
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--competition", choices=["all", *db.COMPETITIONS], default="all")
    args = parser.parse_args()
    competitions = db.COMPETITIONS if args.competition == "all" else [args.competition]
    results = collect(competitions, datetime.now(timezone.utc).date())
    print(f"Collection finished: {results.count('updated')} updated, {results.count('unchanged')} unchanged, "
          f"{results.count('failed')} failed.", flush=True)
    if not results or all(result == "failed" for result in results):
        sys.exit(1)
