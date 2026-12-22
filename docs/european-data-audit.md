# European match data enrichment

Audit date 22 December 2026 UTC. In parallel with MLS integration, the six existing European competition workspaces received an additional complete 2020–21 season and observed team statistics from the [11footy football dataset](https://github.com/fm-devlab/11footy-dataset). The pinned [2026-11-10 release](https://github.com/fm-devlab/11footy-dataset/releases/tag/11footy-2026-11-10) covers the five domestic leagues and Champions League. The enrichment retains previously installed match history and its attributed sources, including the more recent December 2026 open-matchday data.

## Coverage

| Competition | New 2020–21 results | Existing statistic cells filled | Total matches | Matches with shot counts | Matches with possession |
| --- | ---: | ---: | ---: | ---: | ---: |
| Premier League | 380 | 3,724 | 2,439 | 2,439 | 2,234 |
| La Liga | 380 | 3,962 | 2,451 | 2,451 | 2,353 |
| Serie A | 380 | 3,852 | 2,440 | 2,440 | 2,293 |
| Bundesliga | 306 | 3,132 | 1,962 | 1,961 | 1,868 |
| Ligue 1 | 380 | 3,448 | 2,184 | 2,184 | 2,098 |
| Champions League | 125 | 3,092 | 986 | 964 | 930 |
| **Total** | **1,951** | **21,210** | **12,462** | **12,439** | **11,776** |

The counts describe the six installed match datasets following enrichment. Each shot or possession value on each side counts as one statistic cell. Possession is recorded as a percentage. Team possession percentages qualify only when both are observed, in range, and sum to 99–101% to accommodate provider rounding. The corresponding prepared files under `data/analytics/` retain empty fields for unknown counts and percentages. Player valuation and scouting histories were not modified during this match-specific enrichment.

## Source verification and replay

- The script verifies each release ZIP against its published [SHA-256 checksums](https://github.com/fm-devlab/11footy-dataset/releases/download/11footy-2026-11-10/SHA256SUMS) before extracting the relevant CSV tables. Each prepared dataset's companion JSON records release, archive URL, input hash, corroborating reference URL and hash, retrieval time, field-level season counts, source labels, and output CSV hash.
- All 1,951 new results were corroborated by exact match date, season, home team, away team and regulation score against the respective [Football-Data domestic league archives](https://www.football-data.co.uk/data.php) or [OpenFootball's 2020–21 Champions League results](https://raw.githubusercontent.com/openfootball/champions-league/master/2020-21/cl.txt). The script rejects an incomplete or conflicting historical season.
- Existing rows receive statistics only through a unique date, competition, team and regulation-score match. Established spelling aliases are mapped explicitly. Existing populated statistics and other established fields keep their original values; unmatched or conflicting identities do not receive statistics.
- 11footy's documentation distinguishes official report counts and live-feed counts. The import uses report shot counts where available and live-feed counts elsewhere. Possession uses the live-feed percentage. Feed rows with zero fouls and corners for both teams are excluded as uncounted, per the publisher's documentation. The publisher does not identify every upstream feed by name, so the imported fields are attributed to 11footy with the corresponding documented layer. [Data schema and conventions](https://github.com/fm-devlab/11footy-dataset#layers-why-some-facts-come-twice).
- Champions League enrichment covers the main competition and excludes qualifiers. Statistics covering extra time are left empty since the model target is the 90-minute result.
- 11footy supplies its dataset under [CC BY-NC 4.0](https://github.com/fm-devlab/11footy-dataset/releases/download/11footy-2026-11-10/LICENSE), permitting attributed non-commercial adaptation. GOAL AI adapts it by selecting the relevant competition, normalising names and fields, and merging corroborated observations with its historical datasets.

The three alternate player-stat sites supplied for research (FBref, The Analyst and WhoScored) also have European league pages. Automated retrieval of the representative Premier League pages returned HTTP 403 during the audit. No data from those blocked pages was imported. Football-Data's historical CSVs and the pinned 11footy release were accessible, verified and used.

## Champions League score corrections

Two pre-existing OpenFootball 2024–25 records gave the result after extra time without the usual extra-time label. The source reports and the official UEFA goal timelines confirm the following corrections. The 90-minute score is the model's target.

| Fixture | Stored score (after extra time) | Correct regulation score | Official evidence |
| --- | --- | --- | --- |
| PSV vs Juventus, 19 February 2025 | 3–1 | 2–1 | [UEFA full-time report](https://www.uefa.com/newsfiles/UCL/2025/2044483_FR.pdf) |
| Inter vs Barcelona, 6 May 2025 | 4–3 | 3–3 | [UEFA team statistics](https://www.uefa.com/newsfiles/UCL/2025/2044859_TS.pdf) |

Both corrections are recorded in `champions_league_matches.json` and reapplied during an OpenFootball refresh. The 11footy regulation score agrees with the official reports in both cases. Neither match receives a 120-minute shot count or possession measure. All other previously populated scores and counts remain unchanged.

To replay the enrichment or re-apply it after refreshing a competition, run from the repository root:

```bash
python src/projects/enrich_european_matches.py all
python src/projects/train_workspaces.py
```

A single competition slug can replace `all`. The replay verifies release inputs and preserves observed fields already present. No synthetic match or player records are produced by the enrichment.
