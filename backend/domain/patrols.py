"""Capture explicit survey effort and zeros from comparable inspection rounds."""
from datetime import date
from enum import StrEnum

from pydantic import BaseModel, Field

from core.errors import DomainError
from domain.catalog import Reference, building, local_date, pane


class Band(StrEnum):
    MORNING = "morning"
    MIDDAY = "midday"
    EVENING = "evening"


class Weather(StrEnum):
    BRIGHT = "bright"
    OVERCAST = "overcast"
    WET = "wet"


class RoundInput(BaseModel):
    code: Reference
    survey_date: date
    band: Band
    weather: Weather


class ObservationInput(BaseModel):
    pane_code: Reference
    search_minutes: int = Field(ge=1, le=120)
    coverage_pct: int = Field(ge=1, le=100)
    incidents: int = Field(ge=0, le=50)


def patrol_round(conn, code):
    row = conn.execute("SELECT * FROM patrol_rounds WHERE code=%s", (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Patrol round not found")
    return row


def start_round(conn, building_code, body, actor):
    site = building(conn, building_code, lock=True)
    if not date(2000, 1, 1) <= body.survey_date <= local_date(site):
        raise DomainError(422, "Patrol date must be a completed or ongoing survey day")
    return conn.execute(
        "INSERT INTO patrol_rounds (code,building_code,survey_date,band,weather,recorded_by) "
        "VALUES (%s,%s,%s,%s,%s,%s) RETURNING *",
        (body.code, building_code, body.survey_date, body.band.value, body.weather.value, actor),
    ).fetchone()


def observe(conn, round_code, body):
    round_info = patrol_round(conn, round_code)
    building(conn, round_info["building_code"], lock=True)
    inventory = pane(conn, body.pane_code)
    if inventory["building_code"] != round_info["building_code"]:
        raise DomainError(409, "Only panes at this round's building can be observed")
    return conn.execute(
        "INSERT INTO pane_observations (round_code,pane_code,building_code,search_minutes,coverage_pct,incidents) "
        "VALUES (%s,%s,%s,%s,%s,%s) RETURNING *",
        (round_code, body.pane_code, round_info["building_code"],
         body.search_minutes, body.coverage_pct, body.incidents),
    ).fetchone()
