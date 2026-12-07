"""Issue an immutable controlled before-and-after field report."""
from psycopg.types.json import Jsonb

from core.errors import DomainError
from domain.catalog import building
from domain.matched_patrols import load_rounds, pair_rounds
from domain.retrofits import order


def report(conn, code):
    row = conn.execute("SELECT * FROM followup_reports WHERE order_code=%s", (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Signed follow-up evidence not found")
    return row


def aggregate(readings, arm):
    effort = sum(item[f"{arm}_effort"] for item in readings)
    total = sum(item[f"{arm}_count"] for item in readings)
    return {"effective_minutes": effort / 100, "incidents": total, "rate_per_100": total * 10000 / effort}


def summarize(matched):
    before, after = zip(*matched, strict=True) if matched else ((), ())
    if any(len({item["survey_date"] for item in side}) < 3 for side in (before, after)):
        raise DomainError(409, "Before and after each need three matched patrol days with complete control evidence")
    metrics = {
        era: {arm: aggregate(readings, arm) for arm in ("target", "control")}
        for era, readings in (("before", before), ("after", after))
    }
    if any(item["effective_minutes"] < 60 for era in metrics.values() for item in era.values()):
        raise DomainError(409, "Each target and control phase needs 60 matched effective patrol minutes")
    effect = (
        metrics["after"]["target"]["rate_per_100"] - metrics["before"]["target"]["rate_per_100"]
        - metrics["after"]["control"]["rate_per_100"] + metrics["before"]["control"]["rate_per_100"]
    )
    return metrics, effect


def sign(conn, code, actor):
    pending = order(conn, code)
    building(conn, pending["building_code"], lock=True)
    pending = order(conn, code)
    if pending["state"] != "installed":
        raise DomainError(409, "Certification requires a verified installation and an unsigned order")
    if pending["installed_by"] == actor:
        raise DomainError(409, "Installer and certifying inspector must be different")
    before, after = load_rounds(conn, pending)
    matched = pair_rounds(before, after)
    metrics, effect = summarize(matched)
    evidence = [
        {"before_round": early["code"], "after_round": late["code"],
         "before_day": early["survey_date"].isoformat(), "after_day": late["survey_date"].isoformat(),
         "band": early["band"], "weather": early["weather"]}
        for early, late in matched
    ]
    disposition = "close_out" if effect < -1e-9 else "follow_up"
    return conn.execute(
        "INSERT INTO followup_reports (order_code,observed_effect,disposition,paired_rounds,metrics,signed_by) "
        "VALUES (%s,%s,%s,%s,%s,%s) RETURNING *",
        (code, effect, disposition, Jsonb(evidence), Jsonb(metrics), actor),
    ).fetchone()
