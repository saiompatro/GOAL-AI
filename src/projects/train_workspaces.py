"""Retrain, evaluate and persist all registered competition workspaces.

Run: python src/projects/train_workspaces.py
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from projects import analytics, competitions as db, model_store


def train_all(force=True):
    report = {"trained_at": datetime.now(timezone.utc).isoformat(), "competitions": {}}
    changed = False
    model_store.RETRAIN = force
    try:
        analytics._player_model.cache_clear()
        analytics._scout_model.cache_clear()
        analytics._match_model.cache_clear()
        for slug in db.COMPETITIONS:
            bundles = {}
            for kind, trainer in (("valuation", analytics.player_model), ("scouting", analytics.scout_model),
                                  ("match", analytics.match_model)):
                bundle = model_store.load(slug, kind)
                if bundle is None:
                    bundle = trainer(slug)
                    model_store.save(slug, kind, bundle)
                    changed = True
                    print(f"{slug}: trained {kind}", flush=True)
                bundles[kind] = bundle
            valuation, scouting, match = (bundles[kind] for kind in ("valuation", "scouting", "match"))
            report["competitions"][slug] = {
                "valuation": valuation["metrics"], "valuation_source": valuation["provenance"],
                "scouting": {"season": str(scouting["latest"].season.max()), "profiles": len(scouting["outfield"]),
                             "features": scouting["features"], "source": scouting["provenance"]},
                "match": match["metrics"]}
            print(f"{slug}: valuation MAE EUR{valuation['metrics']['mae_eur_m']}m, "
                  f"R2 {valuation['metrics']['r2']}; scouting {len(scouting['outfield'])}; "
                  f"match accuracy {match['metrics']['accuracy']:.1%}", flush=True)
        report_path = model_store.DIRECTORY / "training_report.json"
        if changed or not report_path.exists():
            report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        else:
            print("All model artifacts are current; no training or report changes.", flush=True)
            report = json.loads(report_path.read_text(encoding="utf-8"))
    finally:
        model_store.RETRAIN = False
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--incremental", action="store_true", help="Train only missing or stale model artifacts")
    args = parser.parse_args()
    train_all(force=not args.incremental)
