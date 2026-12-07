"""Match effort-comparable patrol shifts across an installation date."""
from datetime import timedelta
from itertools import groupby


def comparable(left, right):
    return min(left, right) * 4 >= max(left, right) * 3


def load_rounds(conn, order):
    cutoff = order["installed_on"]
    span = timedelta(days=21)
    rows = conn.execute(
        "SELECT r.code,r.survey_date,r.band,r.weather,t.incidents AS target_count,c.incidents AS control_count, "
        "t.search_minutes*t.coverage_pct AS target_effort,c.search_minutes*c.coverage_pct AS control_effort "
        "FROM patrol_rounds r "
        "JOIN pane_observations t ON r.code=t.round_code AND t.pane_code=%s "
        "JOIN pane_observations c ON r.code=c.round_code AND c.pane_code=%s "
        "WHERE r.building_code=%s AND r.survey_date BETWEEN %s AND %s AND r.survey_date<>%s "
        "AND t.coverage_pct>=50 AND c.coverage_pct>=50 "
        "AND t.search_minutes*t.coverage_pct>=1200 AND c.search_minutes*c.coverage_pct>=1200 "
        "ORDER BY r.survey_date,r.band,r.code",
        (order["target_pane"], order["control_pane"], order["building_code"], cutoff-span, cutoff+span, cutoff),
    ).fetchall()
    usable = [row for row in rows if comparable(row["target_effort"], row["control_effort"])]
    return (
        [row for row in usable if row["survey_date"] < cutoff],
        [row for row in usable if row["survey_date"] > cutoff],
    )


def candidates(before, after):
    if (before["band"], before["weather"]) != (after["band"], after["weather"]):
        return False
    return all(comparable(before[f"{arm}_effort"], after[f"{arm}_effort"]) for arm in ("target", "control"))


def pair_preference(pair):
    early, late = pair
    efforts = [row[f"{arm}_effort"] for row in pair for arm in ("target", "control")]
    gap = abs(efforts[0] - efforts[2]) + abs(efforts[1] - efforts[3])
    return (-min(efforts), gap, early["code"], late["code"])


def pair_rounds(before, after):
    # Each date contributes at most one shift, even when a site is surveyed all day.
    before_days = [tuple(group) for _, group in groupby(before, key=lambda row: row["survey_date"])]
    after_days = [tuple(group) for _, group in groupby(after, key=lambda row: row["survey_date"])]
    edges = []
    for early_day in before_days:
        choices = {}
        for index, late_day in enumerate(after_days):
            options = [(early, late) for early in early_day for late in late_day if candidates(early, late)]
            if options:
                choices[index] = min(options, key=pair_preference)
        edges.append(choices)

    assigned = {}

    def augment(left, visited):
        for right in sorted(edges[left], key=lambda index: pair_preference(edges[left][index])):
            if right in visited:
                continue
            visited.add(right)
            if right not in assigned or augment(assigned[right], visited):
                assigned[right] = left
                return True
        return False

    for index in range(len(before_days)):
        augment(index, set())
    matches = sorted(assigned.items(), key=lambda pair: pair[1])
    return [edges[left][right] for right, left in matches]
