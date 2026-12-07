"""Track measured panes and the buildings that own the survey clock."""
from datetime import datetime
from enum import StrEnum
from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, StringConstraints

from core.errors import DomainError

Reference = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Z0-9-]{3,32}$")]


class Glazing(StrEnum):
    MIRROR = "mirror"
    CLEAR = "clear"
    TINTED = "tinted"


class Facade(StrEnum):
    NORTH = "north"
    EAST = "east"
    SOUTH = "south"
    WEST = "west"


class BuildingInput(BaseModel):
    code: Reference
    name: str = Field(min_length=3, max_length=96)
    timezone: str = Field(default="Asia/Shanghai", min_length=2, max_length=64)


class PaneInput(BaseModel):
    code: Reference
    building_code: Reference
    facade: Facade
    glazing: Glazing
    area_m2: float = Field(ge=.25, le=50)
    reflectance: float = Field(ge=0, le=1)
    greenery_distance_m: float = Field(ge=0, le=300)


def building(conn, code, *, lock=False):
    query = "SELECT * FROM buildings WHERE code=%s"
    row = conn.execute(query + (" FOR UPDATE" if lock else ""), (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Building not found")
    return row


def pane(conn, code):
    row = conn.execute("SELECT * FROM facade_panes WHERE code=%s", (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Facade pane not found")
    return row


def local_date(site):
    return datetime.now(ZoneInfo(site["timezone"])).date()


def register_building(conn, body):
    try:
        ZoneInfo(body.timezone)
    except (ZoneInfoNotFoundError, ValueError):
        raise DomainError(422, "Building timezone must be an IANA identifier") from None
    return conn.execute(
        "INSERT INTO buildings (code,name,timezone) VALUES (%s,%s,%s) RETURNING *",
        (body.code, body.name, body.timezone),
    ).fetchone()


def register_pane(conn, body):
    building(conn, body.building_code, lock=True)
    return conn.execute(
        "INSERT INTO facade_panes (code,building_code,facade,glazing,area_m2,reflectance,greenery_distance_m) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *",
        (body.code, body.building_code, body.facade.value, body.glazing.value,
         body.area_m2, body.reflectance, body.greenery_distance_m),
    ).fetchone()
