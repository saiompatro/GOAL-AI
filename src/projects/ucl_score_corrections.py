"""Verified regulation scores for OpenFootball matches with omitted AET markers.

OpenFootball's 2024-25 archive gives the final (120-minute) score for these
fixtures without its usual a.e.t. notation. UEFA's official full-time reports
provide the goal timeline, including the extra-time winners.
"""

CORRECTIONS = {
    ("2025-02-19", "PSV", "Juventus FC"): {
        "published_score": [3, 1], "regulation_score": [2, 1],
        "source_url": "https://www.uefa.com/newsfiles/UCL/2025/2044483_FR.pdf",
    },
    ("2025-05-06", "FC Internazionale Milano", "FC Barcelona"): {
        "published_score": [4, 3], "regulation_score": [3, 3],
        "source_url": "https://www.uefa.com/newsfiles/UCL/2025/2044859_TS.pdf",
    },
}


def regulation_score(date, home, away, home_score, away_score):
    correction = CORRECTIONS.get((date, home, away))
    if correction is None:
        return home_score, away_score
    published = [home_score, away_score]
    if published not in (correction["published_score"], correction["regulation_score"]):
        raise ValueError(f"Unexpected score in UEFA-verified fixture {date}: {home} v {away}")
    return tuple(correction["regulation_score"])


def correction_metadata():
    return [dict(date=date, home_team=home, away_team=away,
                 source="UEFA official match report", **details)
            for (date, home, away), details in CORRECTIONS.items()]
