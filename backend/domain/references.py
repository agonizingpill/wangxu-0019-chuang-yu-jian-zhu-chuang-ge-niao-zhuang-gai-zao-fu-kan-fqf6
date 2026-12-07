"""Maintain an attested reference cohort for the count model."""
from collections import Counter
from hashlib import sha256
import json

from pydantic import BaseModel, Field

from core.errors import DomainError
from domain.catalog import Glazing, Reference


class ReferenceSurvey(BaseModel):
    code: Reference
    glazing: Glazing
    reflectance: float = Field(ge=0, le=1)
    greenery_distance_m: float = Field(ge=0, le=300)
    exposure_minutes: int = Field(ge=60, le=3600)
    incidents: int = Field(ge=0, le=500)


def register_reference(conn, body):
    return conn.execute(
        "INSERT INTO reference_surveys (code,glazing,reflectance,greenery_distance_m,exposure_minutes,incidents) "
        "VALUES (%s,%s,%s,%s,%s,%s) RETURNING *",
        (body.code, body.glazing.value, body.reflectance, body.greenery_distance_m,
         body.exposure_minutes, body.incidents),
    ).fetchone()


def cohort(conn):
    rows = conn.execute("SELECT * FROM reference_surveys ORDER BY code").fetchall()
    distribution = Counter(row["glazing"] for row in rows)
    if len(rows) < 48 or any(distribution[material.value] < 8 for material in Glazing):
        raise DomainError(409, "Reference history lacks enough inspected panes across glazing materials")
    if sum(row["incidents"] for row in rows) == 0:
        raise DomainError(409, "Reference history needs at least one observed incident")
    encoded = json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()
    return rows, sha256(encoded).hexdigest()
