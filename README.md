# GOAL AI

**Football analytics and machine learning platform** for European club football and international matches.

**[Launch the live demo →](https://goal-ai-alpha.vercel.app)** · [Try match prediction](https://goal-ai-alpha.vercel.app/competitions/premier-league/matches)

[![Tests](https://github.com/saiompatro/GOAL-AI/actions/workflows/tests.yml/badge.svg)](https://github.com/saiompatro/GOAL-AI/actions/workflows/tests.yml) ![Python 3.13](https://img.shields.io/badge/Python-3.13-3776AB) ![Flask](https://img.shields.io/badge/Flask-3.1-000000) ![scikit-learn](https://img.shields.io/badge/scikit--learn-1.10-F7931E) [![License: MIT](https://img.shields.io/badge/License-MIT-green)](LICENSE)

GOAL AI combines reproducible data pipelines, chronological model evaluation, and an interactive dashboard. Each competition has its own match predictor, player valuation model, and statistical scouting tools. The World Cup archive adds international team ratings, goal forecasts, scoreline distributions, and player analysis.

| Club competitions | Historical club matches | International results | Player valuation records |
| :---: | :---: | :---: | :---: |
| 6 | 10,511 | 50,093 | 14,695 |

## Demo

[![GOAL AI competition workspace walkthrough](docs/media/goal-ai-demo.jpg)](docs/media/goal-ai-demo.mp4)

[Watch the 24-second walkthrough](docs/media/goal-ai-demo.mp4). The recording shows an earlier design and data snapshot. The [live demo](https://goal-ai-alpha.vercel.app) features the current dashboard and models.

## Features

- **Match predictions** — home win, draw, and away win probabilities, an audit of held-out matches, feature importance and a downloadable confusion matrix.
- **Player valuation** — named-player estimates and custom scenarios from season statistics, alongside dated reference market values and evaluation plots.
- **Player scouting** — standardised per-90 profiles, nearest-neighbour similarity, K-means playing-style groups, position filters and CSV export.
- **Competition workspaces** — Premier League, La Liga, Champions League, Serie A, Bundesliga and Ligue 1, with separate model and data snapshots, form tables and upcoming fixtures.
- **International football** — the complete 104-match 2026 World Cup archive, international Elo ratings, Poisson expected-goal models and historical team/player analysis.

## Live demo

The application is hosted on Vercel and automatically redeploys from `main`. Recruiters can explore every competition and the World Cup archive without cloning the repository or entering an API key. The public deployment uses versioned data snapshots for international predictions and exposes the same match, valuation, scouting and chart endpoints as the local workspace. Tournament data updates are run by the maintainer and published with the repository.

## Run locally

Use **Python 3.13**. The bundled data and model artifacts require no API key for the competition workspaces.

```bash
git clone https://github.com/saiompatro/GOAL-AI.git
cd GOAL-AI
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python src/app.py
```

On Windows, create the environment with `py -3.13 -m venv .venv` and activate it with `.venv\Scripts\Activate.ps1` in PowerShell.

Open [http://127.0.0.1:5000](http://127.0.0.1:5000). Select a competition to explore its models, or visit [/world-cup](http://127.0.0.1:5000/world-cup). Set the `PORT` environment variable to change the server port.

## Model evaluation

The newest season is a held-out test set. Candidate selection uses an earlier validation season, and every match feature uses only information available before its fixture date. Serving models are refitted on the available history after evaluation.

### Match prediction

Four candidates compete using validation log loss: a rolling-form random forest, Elo-enhanced logistic regression, Elo-enhanced random forest, and histogram gradient boosting. Elo and rolling match statistics are updated chronologically, with date-level buffering to prevent same-day score leakage. The selected method was **Elo + logistic regression** in every competition in the December 2026 evaluation.

| Competition | Test matches | Accuracy | Previous RF log loss | Selected log loss |
| --- | ---: | ---: | ---: | ---: |
| Premier League | 154 | 45.5% | 1.087 | **1.038** |
| La Liga | 163 | 52.8% | 0.988 | **0.941** |
| Champions League | 86 | 55.8% | 0.986 | **0.958** |
| Serie A | 160 | 59.4% | 0.962 | **0.960** |
| Bundesliga | 120 | 53.3% | 1.037 | **0.994** |
| Ligue 1 | 123 | 52.0% | 1.042 | **0.996** |

2026–27 in-progress season, evaluated on 806 matches with sufficient previous form. Lower log loss indicates better probabilistic predictions. The original rolling-form random forest is refitted and evaluated on the same split for comparison. Accuracy, prior-frequency baseline, multiclass Brier score and confusion matrices are in the [training report](models/workspaces/training_report.json).

### Player valuation

Linear regression and regularized quadratic regression candidates are selected by MAE on an earlier season. The target is an observed market valuation recorded one to 90 days after the final match of a season. Named-player estimates use the holdout estimator; custom scenarios use the all-data refit.

| Competition | Linear MAE (€m) | Selected MAE (€m) |
| --- | ---: | ---: |
| Premier League | 11.17 | **10.15** |
| La Liga | 8.74 | **7.84** |
| Champions League | 15.16 | **13.88** |
| Serie A | 6.10 | **5.63** |
| Bundesliga | 6.78 | **5.95** |
| Ligue 1 | 5.84 | **5.23** |

Held-out player seasons differ by competition according to source coverage. Market valuations are inherently noisy estimates of value and the output should be interpreted in that context.

## Architecture

```mermaid
flowchart LR
    S[Football data sources] --> P[Validation and preparation]
    P --> D[(Versioned CSV and JSON snapshots)]
    D --> T[Temporal features and training]
    T --> M[(Model artifacts and reports)]
    D --> A[Flask workspace API]
    M --> A
    A --> W[Interactive dashboard]
    A --> E[CSV and PNG exports]
```

| Directory | Purpose |
| --- | --- |
| `src/projects/` | Competition registry, match and valuation modeling, scouting, preparation and API blueprint |
| `src/projects/match_modeling.py` | Date-safe feature engineering, model selection, evaluation and inference inputs |
| `src/` | International and legacy club engines, scoring, API application and data refresh |
| `web/` | HTML, CSS and JavaScript dashboard |
| `data/analytics/` | Independently prepared match, valuation and scouting snapshots with provenance |
| `data/club/` | Long-run domestic history and derived feature tables |
| `models/` | Trained artifacts, validation reports and model metadata |
| `tests/` | Leakage, refresh, model, export and route regression tests |

## Data coverage and provenance

Match and fixture snapshots were refreshed **December 2026** using the attributed [open-matchday](https://github.com/oladeeayo/open-matchday) compilation, with domestic fixtures and scores through December 13–20 and Champions League league-phase results through December 9. Earlier domestic seasons retain the installed [Football-Data](https://www.football-data.co.uk/data.php) observations and the [OpenFootball](https://github.com/openfootball/football.json) score-only additions. The Premier League availability snapshot comes from [FPL-Elo-Insights](https://github.com/olbauday/FPL-Elo-Insights).

- **International:** [martj42/international_results](https://github.com/martj42/international_results) (CC0), through November 17, 2026, including extra time and excluding shootout goals. See the [pinned source manifest](data/international_source.json).
- **Valuation:** [Transfermarkt-derived player data](https://github.com/dcaribou/transfermarkt-datasets), through the 2025–26 season for four domestic leagues and 2024–25 for Ligue 1 and Champions League.
- **Scouting:** 2024–25 FBref-derived Big Five profiles with seven observed performance measures; Champions League has basic goals/assists comparisons. See the [player data audit](docs/player-data-audit.md) for schemas, checksums, and coverage.

Every competition snapshot includes source information, retrieval date, and coverage metadata. Shots excluded by a provider stay missing, and scouting/valuation directories reflect historical seasons. The international squad and FIFA ranking files are archived snapshots. The dashboard's match predictions are analytical scenarios and should be interpreted as probabilities.

## Rebuild and refresh

```bash
# Refresh current-season European match snapshots and fixtures
python src/projects/refresh_data.py all --open-matchday --years 2026
python src/projects/refresh_data.py all --fixtures --years 2026
python src/projects/refresh_data.py premier-league --availability --years 2026

# Retrain the 18 competition models
python src/projects/train_workspaces.py

# Sync score-only domestic history and rebuild legacy club models
python src/fetch_club_results.py --installed
python src/club_features.py
python src/train_league.py

# Recreate international archive, features and models
python src/refresh_international.py
python src/recent_stats.py
python src/features.py
python src/train.py
```

Snapshots are validated before replacement. Workspace model signatures include source contents, implementation hashes, dependency versions, and artifact hashes. Stale artifacts are rebuilt locally. For audited player data preparation, import formats, optional token setup, and API documentation, see [the workspace reference](docs/workspaces.md).

## Quality checks

```bash
python -m unittest discover -s tests -v
```

The suite exercises all six competition workspaces, date-safe features, season holdouts, source validation, refresh preservation, named-player evaluation, probability totals, compatibility routes, scouting filters, and export endpoints. GitHub Actions runs the suite on pushes and pull requests.

## License

The application code is licensed under the [MIT License](LICENSE). Data retains the terms of its respective publishers. The current-season [open-matchday compilation](https://github.com/oladeeayo/open-matchday/blob/master/DISCLAIMER.md) is attributed for informational, non-commercial use; its upstream providers include [FixtureDownload](https://fixturedownload.com) and [OpenLigaDB](https://www.openligadb.de). GOAL AI is a research and portfolio project.
