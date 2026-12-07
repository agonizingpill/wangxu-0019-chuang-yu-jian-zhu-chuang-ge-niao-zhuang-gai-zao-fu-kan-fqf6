"""Persist effort-normalized screening estimates for a measured untreated pane."""
from pydantic import BaseModel, Field

from core.errors import DomainError
from core.jobs import enqueue
from domain.catalog import pane
from domain.references import cohort
from domain.risk_model import estimate


class ScreenInput(BaseModel):
    exposure_minutes: int = Field(ge=60, le=3600)


def queue_screening(conn, code, body):
    pane(conn, code)
    return enqueue(conn, "screen_facade", {"code": code, "minutes": body.exposure_minutes})


def screening(conn, code, screen_id):
    row = conn.execute(
        "SELECT * FROM pane_screenings WHERE pane_code=%s AND id=%s", (code, screen_id),
    ).fetchone()
    if row is None:
        raise DomainError(404, "Screening estimate not found for this pane")
    return view(row)


def view(row):
    rate = row["predicted_incidents"] * 100 / row["exposure_minutes"]
    return {**row, "incidents_per_100_minutes": rate, "priority": rate >= .50}


def calculate(conn, code, minutes):
    measured = pane(conn, code)
    evidence, digest = cohort(conn)
    matching_exposures = [row["exposure_minutes"] for row in evidence if row["glazing"] == measured["glazing"]]
    if not min(matching_exposures) <= minutes <= max(matching_exposures):
        raise DomainError(409, "Requested effort is outside the training range for this glazing")
    projected = estimate(measured, minutes, evidence)
    row = conn.execute(
        "INSERT INTO pane_screenings (pane_code,exposure_minutes,predicted_incidents,training_digest,training_count) "
        "VALUES (%s,%s,%s,%s,%s) RETURNING id,pane_code,exposure_minutes,predicted_incidents,training_digest,training_count",
        (code, minutes, projected, digest, len(evidence)),
    ).fetchone()
    return view(row)
