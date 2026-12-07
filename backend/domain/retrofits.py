"""Record a non-overlapping intervention and its measured untreated control."""
from datetime import date
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from core.errors import DomainError
from domain.catalog import Reference, building, local_date, pane
from domain.screenings import screening


class Measure(StrEnum):
    EXTERIOR_PATTERN = "exterior_pattern"
    EXTERNAL_SCREEN = "external_screen"
    OPAQUE_PANEL = "opaque_panel"


class OrderInput(BaseModel):
    code: Reference
    target_pane: Reference
    control_pane: Reference
    screening_id: int = Field(gt=0)
    measure: Measure
    purpose: Annotated[str, StringConstraints(strip_whitespace=True, min_length=8, max_length=300)]


class InstallationInput(BaseModel):
    installed_on: date
    installation_ref: Reference


def order(conn, code):
    row = conn.execute(
        "SELECT r.*, CASE WHEN f.order_code IS NOT NULL THEN 'certified' "
        "WHEN r.installed_on IS NOT NULL THEN 'installed' ELSE 'planned' END AS state "
        "FROM retrofit_orders r LEFT JOIN followup_reports f ON r.code=f.order_code WHERE r.code=%s", (code,),
    ).fetchone()
    if row is None:
        raise DomainError(404, "Retrofit order not found")
    return row


def open_order(conn, building_code, body, actor):
    building(conn, building_code, lock=True)
    target, control = (pane(conn, key) for key in (body.target_pane, body.control_pane))
    if target["code"] == control["code"] or any(p["building_code"] != building_code for p in (target, control)):
        raise DomainError(409, "A distinct control pane at this building is required")
    area_ratio = min(target["area_m2"], control["area_m2"]) / max(target["area_m2"], control["area_m2"])
    if (
        target["facade"] != control["facade"] or target["glazing"] != control["glazing"]
        or abs(target["reflectance"] - control["reflectance"]) > .20 or area_ratio < .75
    ):
        raise DomainError(409, "Control must use comparable glazing, reflectance and area on the same facade")
    screening(conn, body.target_pane, body.screening_id)
    scope = [body.target_pane, body.control_pane]
    occupied = conn.execute(
        "SELECT 1 FROM retrofit_orders r LEFT JOIN followup_reports f ON f.order_code=r.code "
        "WHERE r.building_code=%s AND ("
        "(f.order_code IS NULL AND (r.target_pane=ANY(%s) OR r.control_pane=ANY(%s))) OR "
        "(r.installed_on IS NOT NULL AND r.target_pane=ANY(%s))) LIMIT 1",
        (building_code, scope, scope, scope),
    ).fetchone()
    if occupied:
        raise DomainError(409, "A pane already participates in an evaluation or its untreated baseline has changed")
    conn.execute(
        "INSERT INTO retrofit_orders (code,building_code,target_pane,control_pane,screening_id,measure,purpose,opened_by) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
        (body.code, building_code, body.target_pane, body.control_pane, body.screening_id,
         body.measure.value, body.purpose, actor),
    )
    return order(conn, body.code)


def record_installation(conn, code, body, actor):
    observed = order(conn, code)
    site = building(conn, observed["building_code"], lock=True)
    observed = order(conn, code)
    if observed["state"] != "planned":
        raise DomainError(409, "Only a planned intervention accepts an installation receipt")
    if not date(2000, 1, 1) <= body.installed_on <= local_date(site):
        raise DomainError(422, "Installation date must be an actual completed work date")
    conn.execute(
        "UPDATE retrofit_orders SET installed_on=%s,installation_ref=%s,installed_by=%s WHERE code=%s",
        (body.installed_on, body.installation_ref, actor, code),
    )
    return order(conn, code)
