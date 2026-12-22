# MLS player data audit

Collected and verified on 22 December 2026. This is an observed MLS regular-season snapshot. No generated player records, estimated missing statistics or synthetic valuation targets are included.

## Sources evaluated

| Source | Result |
| --- | --- |
| [MLS official player statistics](https://www.mlssoccer.com/stats/players/) | The league's public JSON feed was reachable and returned player-club totals for each 2021–2026 regular season. The official individual player profile feed supplied birth dates and position/club history. |
| [FBref MLS statistics](https://fbref.com/en/comps/22/Major-League-Soccer-Stats) | Direct access returned HTTP 403. FBref also removed its previous provider's advanced data in January 2026. |
| [Opta Analyst MLS](https://theanalyst.com/competition/mls) | Public competition page was visible through a web search, but the direct request returned HTTP 403. No complete machine-readable MLS player-season table was verified. |
| [WhoScored MLS 2025](https://www.whoscored.com/regions/233/tournaments/85/seasons/10568/stages/24001/show/usa-major-league-soccer-2025) | Direct access returned HTTP 403. No verified dataset imported. |
| [Transfermarkt via dcaribou](https://github.com/dcaribou/transfermarkt-datasets) | Pinned player profiles and dated market valuations contain MLS participants. Its downloaded appearances table contained zero records for MLS match IDs, so the official league statistics supply the performance features. |

The MLS regular-season competition ID is `MLS-COM-000001`. Its seasons are discovered through the [official season index](https://stats-api.mlssoccer.com/competitions/MLS-COM-000001/seasons). The player statistics feed is `https://sportapi.mlssoccer.com/api/stats/players/competition/{competition}/season/{season}/order/goals/desc?pageSize=1200&page=1`. The [2025 request](https://sportapi.mlssoccer.com/api/stats/players/competition/MLS-COM-000001/season/MLS-SEA-0001K9/order/goals/desc?pageSize=1200&page=1) returns 1,013 rows. Individual profiles use `https://stats-api.mlssoccer.com/players/{player_id}`, for example [Messi's official profile](https://stats-api.mlssoccer.com/players/MLS-OBJ-000396). Match and standings data used for reconciliation come from the installed MLS match snapshot and its separate provenance file.

## Coverage and integrity

| Season | Player-club rows returned | Matches | Teams | Goals including own goals | Normalized player minutes | Valuation rows with verified target |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2021 | 817 | 459 | 27 | 1,281 | 906,909 | 405 |
| 2022 | 810 | 476 | 28 | 1,409 | 940,045 | 442 |
| 2023 | 959 | 493 | 29 | 1,359 | 975,084 | 440 |
| 2024 | 948 | 493 | 29 | 1,552 | 974,483 | 487 |
| 2025 | 1,013 | 510 | 30 | 1,530 | 1,007,650 | 599 |
| 2026 | 1,053 | 510 | 30 | 1,657 | 1,007,730 | 0 |

The sum of league goals and own goals equals the match-score totals for every regular season. All club IDs agree with the independently validated official match snapshot, every club played 34 matches, and recorded normalized player minutes cover approximately 99.7–99.9% of nominal 22-player match minutes.

Player records with positive normalized minutes represented 1,910 distinct official player IDs across six seasons. Individual profiles were returned for 1,875 of those IDs. The remaining 35 returned HTTP 404. Additional player-seasons were omitted where the profile lacked a usable birth date or an unambiguous position for the historical primary club. The official profile history entries do not have dates, so the position is a club-level profile descriptor. Age is calculated from birth date at the final regular-season match.

The pipeline combines multiple player-club rows by stable MLS player ID, sums the observed totals and displays the club with most minutes. It excludes players with zero minutes and checks required numeric fields for missing, negative or nonfinite values.

### Valuation

The installed valuation dataset has **2,373** player-seasons from 2021–2025. Identity links use an exact birth date, an exact normalized official full name or documented alias, and a Transfermarkt valuation club matching one of the official MLS appearance clubs in the relevant season or the following 90 days. Normalization removes accents, spaces and punctuation. Links that map one source ID to multiple IDs in the other source are excluded. Both IDs remain in each output row.

The first recorded valuation strictly after the regular-season cutoff and within 90 days becomes the target if positive. The source is an estimate of market value in euros. This is the same target and timing policy as the other competition workspaces. The pinned valuation file ends on 12 June 2026, before the 2026 MLS regular-season cutoff, so it provides no valid 2026 full-season targets. Historical valuation rows retain a consistent Transfermarkt display name.

As a spot check, the 2025 official MLS player record for Lionel Messi has 2,420 normalized minutes, 29 goals and 16 first assists. The matched Transfermarkt ID is 28003, with a EUR 15 million valuation on 11 December 2025, after the 19 October 2025 UTC regular-season cutoff. The league also reports three secondary assists; those are intentionally separate from the first-assist field.

[MLS 2025 player feed](https://sportapi.mlssoccer.com/api/stats/players/competition/MLS-COM-000001/season/MLS-SEA-0001K9/order/goals/desc?pageSize=1200&page=1) · [Pinned Transfermarkt profile and valuation input checksums](player-source-manifest.json)

### Scouting

The installed **2026** scouting dataset has 781 usable profiles, including 570 outfield players exceeding or meeting the 270-minute comparison threshold. Scouting depends only on official player statistics and profiles. The scouting model uses the following seven observed fields.

| Application field | Official field |
| --- | --- |
| Goals | `goals` |
| Assists | `assists` (first assists) |
| Shots | `shots_at_goal_sum` |
| Shot assists | `assists_shot_at_goal` |
| Completed passes | `passes_successful_sum` |
| Clearances | `defensive_clearances` |
| Aerial duels won | `tackling_games_air_won` |

The MLS field definitions differ from the historical FBref Big Five feature set. MLS shot assists and aerial duels won retain their own labels. Dribbles, general tackles and outfield interceptions have no validated equivalent in this feed.

## Rebuild

Use the installed dependencies and verified MLS match snapshot.

```sh
python src/projects/mls_players.py --download
python src/projects/train_workspaces.py
```

`--download` fetches missing official data and audited valuation inputs. `--refresh` fetches the official season index and player-stat responses again while retaining cached individual historical player profile responses. The current build explicitly covers the six completed 34-match regular seasons in 2021–2026. The different 2027 competition format requires a separately validated regular-season definition.

Raw player statistics and profile responses are cached under `data/raw/player_sources/`, which is Git-ignored. The companion JSON metadata beside `mls_players.csv` and `mls_scouting.csv` records request URLs and response SHA-256 digests, response row counts, collection dates, the digest of the complete individual-profile response inventory, match snapshot digest, identity linkage coverage and prepared CSV checksum. The Transfermarkt inputs must match their pinned checksums in [the existing player manifest](player-source-manifest.json).

## Data rights

The official endpoints returned data without authentication. An open redistribution license for the official MLS data was not verified. The [MLS terms of service](https://www.mlssoccer.com/legal/terms-of-service) restrict database scraping, reproduction and other reuse of website and service content, including statistics. Permission and applicable rights should be resolved before public or commercial use and additional automated collection. The original [Transfermarkt-derived repository](https://github.com/dcaribou/transfermarkt-datasets/blob/master/LICENSE) carries a CC0 dedication for its compilation. That does not establish the underlying provider's separate rights.
