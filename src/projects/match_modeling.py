"""Pre-match feature construction and temporal model selection for competition workspaces."""
from collections import defaultdict, deque

import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.ensemble import RandomForestClassifier, HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, confusion_matrix, log_loss
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler


def build_match_features(df, window=6):
    """Build rolling form and Elo using only games on strictly earlier dates."""
    optional = [stat for stat in ("shots", "possession") if all(
        f"{side}_{stat}" in df and df[f"{side}_{stat}"].notna().any() for side in ("home", "away"))]
    history = defaultdict(lambda: deque(maxlen=window))
    ratings = defaultdict(lambda: 1500.0)
    rows = []

    def snapshot(team):
        games = history[team]
        out = {key: float(np.mean([g[key] for g in games])) if games else default
               for key, default in [("form", 1.0), ("scored", 1.3), ("conceded", 1.3)]}
        for key in optional:
            values = [g[key] for g in games if pd.notna(g.get(key))]
            out[key] = float(np.mean(values)) if values else np.nan
        out["elo"] = ratings[team]
        return out

    def features(home, away, neutral):
        h, a = snapshot(home), snapshot(away)
        return matchup(h, a, neutral)

    for _, day in df.sort_values("date", kind="stable").groupby("date", sort=False):
        deltas = defaultdict(float)
        games = day.to_dict("records")
        for r in games:
            home, away = r["home_team"], r["away_team"]
            hs, aws = r["home_score"], r["away_score"]
            target = 0 if hs > aws else 1 if hs == aws else 2
            neutral = bool(r.get("neutral", 0))
            feat = features(home, away, neutral)
            if len(history[home]) >= 3 and len(history[away]) >= 3:
                rows.append({**r, **feat, "target": target})
            expected = 1 / (1 + 10 ** (-(ratings[home] - ratings[away] + (0 if neutral else 65)) / 400))
            actual = (1.0, 0.5, 0.0)[target]
            delta = 24 * (actual - expected)
            deltas[home] += delta
            deltas[away] -= delta
        # Date-only feeds cannot establish the order of fixtures within a day.
        for r in games:
            hs, aws = r["home_score"], r["away_score"]
            for team, side, gf, ga in ((r["home_team"], "home", hs, aws), (r["away_team"], "away", aws, hs)):
                history[team].append({"form": 3 if gf > ga else 1 if gf == ga else 0, "scored": gf, "conceded": ga,
                                      **{key: r.get(f"{side}_{key}", np.nan) for key in optional}})
        for team, delta in deltas.items():
            ratings[team] += delta
    names = [f"{side}_{key}" for side in ("home", "away") for key in ("form", "scored", "conceded", *optional)]
    names += ["home_advantage", "elo_diff"]
    return pd.DataFrame(rows), names, {team: snapshot(team) for team in history}, history


def matchup(home, away, neutral):
    return {**{f"home_{k}": v for k, v in home.items() if k != "elo"},
            **{f"away_{k}": v for k, v in away.items() if k != "elo"},
            "home_advantage": 0.0 if neutral else 1.0, "elo_diff": home["elo"] - away["elo"]}


def probability(model, frame):
    raw = model.predict_proba(frame)
    proba = np.zeros((len(frame), 3))
    proba[:, model.classes_.astype(int)] = raw
    return proba


def train_match(df, provenance):
    table, features, state, history = build_match_features(df)
    seasons = sorted(table.season.unique())
    if len(seasons) < 2:
        raise ValueError("At least two seasons are needed for chronological evaluation")
    holdout = seasons[-1]
    train, test = table[table.season < holdout], table[table.season == holdout]
    if len(train) < 30 or len(test) < 10:
        raise ValueError("Not enough history for a reliable train/test split")
    # A statistic available only in the test season cannot inform model selection.
    fit_history = train[train.season < seasons[-2]] if len(seasons) >= 3 else train
    features = [f for f in features if fit_history[f].notna().any()]
    forest = make_pipeline(SimpleImputer(strategy="median"), RandomForestClassifier(
        n_estimators=160, min_samples_leaf=8, max_depth=9, random_state=17, n_jobs=2))
    original = [f for f in features if f != "elo_diff"]
    candidates = {
        "Rolling-form random forest": (forest, original),
        "Elo + logistic regression": (make_pipeline(SimpleImputer(strategy="median"), StandardScaler(),
            LogisticRegression(alpha=1 / 0.3, max_iter=1000)), features),
        "Elo + random forest": (clone(forest), features),
        "Elo + histogram boosting": (HistGradientBoostingClassifier(max_iter=120, max_leaf_nodes=9,
            learning_rate=.05, l2_regularization=3, early_stopping=False, random_state=17), features),
    }
    # Select exclusively on an earlier season. The newest season is never used for selection.
    validation = {}
    selected = next(iter(candidates))
    if len(seasons) >= 3:
        fit = train[train.season < seasons[-2]]
        valid = train[train.season == seasons[-2]]
        if fit.target.nunique() == 3 and len(valid) >= 10:
            for name, (estimator, cols) in candidates.items():
                estimator = clone(estimator).fit(fit[cols], fit.target)
                validation[name] = float(log_loss(valid.target, probability(estimator, valid[cols]), labels=[0, 1, 2]))
            selected = min(validation, key=validation.get)
    prototype, cols = candidates[selected]
    clf = clone(prototype).fit(train[cols], train.target)
    proba = probability(clf, test[cols])
    pred = proba.argmax(axis=1)
    baseline_model = clone(forest).fit(train[original], train.target)
    baseline_proba = probability(baseline_model, test[original])
    prior = train.target.value_counts(normalize=True).reindex([0, 1, 2], fill_value=0).values
    metrics = dict(accuracy=round(accuracy_score(test.target, pred), 3),
                   baseline=round(float((test.target == 0).mean()), 3),
                   log_loss=round(log_loss(test.target, proba, labels=[0, 1, 2]), 3),
                   brier=round(float(np.mean(np.sum((proba - np.eye(3)[test.target]) ** 2, axis=1))), 3),
                   prior_log_loss=round(log_loss(test.target, np.tile(prior, (len(test), 1)), labels=[0, 1, 2]), 3),
                   previous_model_log_loss=round(log_loss(test.target, baseline_proba, labels=[0, 1, 2]), 3),
                   previous_model_accuracy=round(accuracy_score(test.target, baseline_proba.argmax(axis=1)), 3),
                   validation_season=seasons[-2] if validation else None,
                   validation_log_loss={k: round(v, 4) for k, v in validation.items()},
                   n_train=len(train), n_test=len(test), test_season=holdout,
                   train_end=str(train.date.max()), test_start=str(test.date.min()),
                   method=selected, confusion=confusion_matrix(test.target, pred, labels=[0, 1, 2]).tolist())
    audit = test[["date", "home_team", "away_team", "target"]].copy()
    audit["predicted"] = pred
    audit["correct"] = audit.target == audit.predicted
    # Held-out permutation importance is comparable across the candidate algorithms.
    weights = permutation_importance(clf, test[cols], test.target, scoring="neg_log_loss",
                                     n_repeats=3, random_state=17).importances_mean
    weights = np.maximum(weights, 0)
    if weights.sum():
        weights /= weights.sum()
    importance = sorted([{"feature": f, "importance": round(float(w), 3)} for f, w in zip(cols, weights)],
                        key=lambda x: -x["importance"])
    served = clone(prototype).fit(table[cols], table.target)
    return dict(clf=served, metrics=metrics, features=cols, state=state, history=dict(history),
                provenance=provenance, audit=audit.tail(15).to_dict("records"), importance=importance)
