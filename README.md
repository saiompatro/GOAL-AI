# GOAL AI

**Football analytics and machine learning platform** for European and North American club football and international matches.

**[Launch the live demo →](https://goal-ai-lvfu.onrender.com)** · [Try match prediction](https://goal-ai-lvfu.onrender.com/competitions/premier-league/matches)

[![Tests](https://github.com/saiompatro/GOAL-AI/actions/workflows/tests.yml/badge.svg)](https://github.com/saiompatro/GOAL-AI/actions/workflows/tests.yml) ![Python 3.13](https://img.shields.io/badge/Python-3.13-3776AB) ![Flask](https://img.shields.io/badge/Flask-3.1-000000) ![scikit-learn](https://img.shields.io/badge/scikit--learn-1.10-F7931E) [![License: MIT](https://img.shields.io/badge/License-MIT-green)](LICENSE)

GOAL AI combines reproducible data pipelines, chronological model evaluation, and an interactive dashboard. Each competition has its own match predictor, player valuation model, and statistical scouting tools. The World Cup archive adds international team ratings, goal forecasts, scoreline distributions, and player analysis.

| Club competitions | Historical club matches | International results | Player valuation records |
| :---: | :---: | :---: | :---: |
| 7 | 15,403 | 50,093 | 17,068 |

## Demo

[![GOAL AI competition workspace walkthrough](docs/media/goal-ai-demo.jpg)](docs/media/goal-ai-demo.mp4)

[Watch the 24-second walkthrough](docs/media/goal-ai-demo.mp4). The recording shows an earlier design and data snapshot.

## Features

- **Match predictions** — home win, draw, and away win probabilities, an audit of held-out matches, feature importance and a downloadable confusion matrix.
- **Player valuation** — named-player estimates and custom scenarios from season statistics, alongside dated reference market values and evaluation plots.
- **Player scouting** — standardised per-90 profiles, nearest-neighbour similarity, K-means playing-style groups, position filters and CSV export.
- **Competition workspaces** — Premier League, La Liga, Champions League, Serie A, Bundesliga, Ligue 1 and Major League Soccer (MLS), with separate model and data snapshots, form tables and upcoming fixtures.
- **International football** — the complete 104-match 2026 World Cup archive, international Elo ratings, Poisson expected-goal models and historical team/player analysis.

## Hosting

The application is configured for [Render's free web service](https://goal-ai-lvfu.onrender.com) and automatic deployments from `main`. The public deployment uses versioned data snapshots for international predictions and exposes the same match, valuation, scouting and chart endpoints as the local workspace. Tournament data updates are run by the maintainer and published with the repository. See [Render free hosting](#render-free-hosting) for deployment settings.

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

Four candidates compete using validation log loss: a rolling-form random forest, Elo-enhanced logistic regression, Elo-enhanced random forest, and histogram gradient boosting. Elo and rolling match statistics are updated chronologically, with date-level buffering to prevent same-day score leakage. The December 2026 evaluation selected **Elo + logistic regression** for six competitions and **Elo + random forest** for La Liga.

| Competition | Test matches | Accuracy | Previous RF log loss | Selected log loss |
| --- | ---: | ---: | ---: | ---: |
| Premier League | 154 | 46.8% | 1.059 | **1.030** |
| La Liga | 163 | 55.2% | 0.969 | **0.957** |
| Champions League | 86 | 55.8% | 0.990 | **0.966** |
| Serie A | 160 | 58.1% | **0.943** | 0.948 |
| Bundesliga | 120 | 55.8% | 0.991 | **0.972** |
| Ligue 1 | 123 | 51.2% | 0.989 | **0.980** |
| Major League Soccer | 510 | 48.6% | 1.054 | **1.047** |

Evaluation uses the in-progress European 2026–27 season (806 matches with sufficient prior form) and the completed MLS 2026 regular season (510 matches). Lower log loss indicates better probabilistic predictions. The rolling-form random forest is refitted and evaluated on the same split for comparison. Candidate selection uses an earlier season, which is why Serie A's selected model can have a slightly higher test log loss. Accuracy, prior-frequency baseline, multiclass Brier score and confusion matrices are in the [training report](models/workspaces/training_report.json).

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
| Major League Soccer | 1.00 | **0.93** |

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

- **European history:** [11footy](https://github.com/fm-devlab/11footy-dataset) adds 1,951 corroborated 2020–21 matches and 21,210 previously missing observed shot and possession fields across the six European competitions. Two Champions League regulation-time scores were verified from UEFA reports and corrected. See the [European data audit](docs/european-data-audit.md).
- **MLS:** The [official league schedule](https://www.mlssoccer.com/schedule/scores) and [player stats](https://www.mlssoccer.com/stats/) supply 2,941 regular-season results (2021–2026), 198 confirmed 2027 Sprint Season fixtures, and 781 player scouting profiles for 2026. [American Soccer Analysis](https://app.americansocceranalysis.com/api/v1/__docs__/) supplies observed shot counts for 2,929 of those matches. The valuation dataset includes 2,373 player-seasons with verified identities and dated Transfermarkt-derived targets through 2025. See the [MLS player data audit](docs/mls-player-audit.md).
- **International:** [martj42/international_results](https://github.com/martj42/international_results) (CC0), through November 17, 2026, including extra time and excluding shootout goals. See the [pinned source manifest](data/international_source.json).
- **Valuation:** [Transfermarkt-derived player data](https://github.com/dcaribou/transfermarkt-datasets), through the 2025–26 season for four domestic leagues and 2024–25 for Ligue 1 and Champions League.
- **Scouting:** 2024–25 FBref-derived Big Five profiles with seven observed performance measures; Champions League has basic goals/assists comparisons. See the [player data audit](docs/player-data-audit.md) for schemas, checksums, and coverage.

Every competition snapshot includes source information, retrieval date, and coverage metadata. Shots excluded by a provider stay missing, and scouting/valuation directories reflect historical seasons. The international squad and FIFA ranking files are archived snapshots. The dashboard's match predictions are analytical scenarios and should be interpreted as probabilities.

## Rebuild and refresh

```bash
# Refresh current-season match snapshots and European fixtures
python src/projects/refresh_data.py all --open-matchday --years 2026
python src/projects/refresh_data.py all --fixtures --years 2026
python src/projects/refresh_data.py premier-league --availability --years 2026

# Refresh MLS results and the upcoming Sprint Season fixture schedule
python src/projects/refresh_data.py mls --years 2021 2022 2023 2024 2025 2026
python src/projects/refresh_data.py mls --fixtures --years 2027
python src/projects/mls_players.py --download

# Reproduce the corroborated European history/statistics enrichment
python src/projects/enrich_european_matches.py all

# Retrain the 21 competition models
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

## Scheduled data collection and model training

[Refresh data and train models](.github/workflows/refresh-models.yml) runs every Monday at 06:37 UTC on a standard GitHub Actions runner. The repository is public, so standard runner compute is free. Each run:

1. Collects current-season match results, upcoming fixtures across the seven competition workspaces, and Premier League player availability using the existing attributed sources. Unavailable or conflicting feeds preserve the previous snapshot.
2. Trains and evaluates only missing or stale workspace models. Unchanged data and model artifacts retain their existing versions.
3. Runs the regression suite and publishes changed snapshots and their model artifacts together on `main`, triggering deployments configured to follow commits to that branch.

Run the workflow manually from the [Actions tab](https://github.com/saiompatro/GOAL-AI/actions/workflows/refresh-models.yml) to refresh a specific competition or rebuild all 21 workspace models in training-only mode. The job has a 30-minute limit. Its logs report which sources changed, which failed, and which models were rebuilt. Provider failures are retried on subsequent runs. The archived World Cup, valuation and scouting datasets retain their audited snapshots. MLS collection supports calendar-year seasons through the 2027 Sprint Season, and new European seasons may require source team-name mappings.

The equivalent local commands are:

```bash
python src/projects/scheduled_refresh.py
python src/projects/train_workspaces.py --incremental
```

### Render free hosting

The included [Render Blueprint](render.yaml) creates a single Free Python web service with one Gunicorn worker, pinned Python and model dependencies, and public snapshot mode. For an existing Render service, use these settings on the connected `main` branch:

| Setting | Value |
| --- | --- |
| Instance type | Free |
| Build command | `pip install -r requirements.txt gunicorn==23.0.0` |
| Start command | `gunicorn --workers 1 --threads 2 --timeout 90 --bind 0.0.0.0:$PORT app:app` |
| Environment | `PYTHON_VERSION=3.13.18`, `GOAL_PUBLIC_DEMO=1`, `OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`, `MPLCONFIGDIR=/tmp/goal-ai-matplotlib` |
| Auto-deploy | On Commit |

The GitHub workflow performs downloads and training even while Render is asleep. Render serves the committed data and models, including after a restart or cold start. Weekly publication and unchanged-data checks limit rebuilds to approximately four or five scheduled deployments per month, when data changes. Enable Actions and merge the workflow into `main` to activate the schedule. See [Render's free instance limits](https://render.com/docs/free) and [GitHub Actions billing](https://docs.github.com/en/actions/concepts/billing-and-usage).

## Quality checks

```bash
python -m unittest discover -s tests -v
```

The suite exercises all seven competition workspaces, date-safe features, season holdouts, source validation, refresh preservation, named-player evaluation, probability totals, compatibility routes, scouting filters, and export endpoints. GitHub Actions runs the suite on pushes and pull requests.

## License

The application code is licensed under the [MIT License](LICENSE). Data retains the terms of its respective publishers. The current-season [open-matchday compilation](https://github.com/oladeeayo/open-matchday/blob/master/DISCLAIMER.md) is attributed for informational, non-commercial use. 11footy data is attributed under [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/), and American Soccer Analysis shot fields are attributed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Official MLS data is publicly accessible, but an open redistribution license was not verified. Review the [MLS terms of service](https://www.mlssoccer.com/legal/terms-of-service) before public distribution. GOAL AI is a research and portfolio project.
