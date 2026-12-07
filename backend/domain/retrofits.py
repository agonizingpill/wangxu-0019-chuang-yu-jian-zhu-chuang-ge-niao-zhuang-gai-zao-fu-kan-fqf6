"""Record a non-overlapping intervention and its measured untreated control."""
from datetime import date
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from core.errors import DomainError
from domain.catalog import Reference, building, local_date, pane
from domain.control_queue import sync_building_queue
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
    # 同一目标窗只能有一张改造单：改造对象不可重复登记。
    duplicate_target = conn.execute(
        "SELECT code FROM retrofit_orders WHERE building_code=%s AND target_pane=%s",
        (building_code, body.target_pane),
    ).fetchone()
    if duplicate_target:
        raise DomainError(409, "该目标窗格已登记改造单，同一窗格不能重复登记改造")
    # 新对照窗若已经施工，其“空白基线”已变化，不能再作为新单的空白对照。
    retrofitted_control = conn.execute(
        "SELECT code FROM retrofit_orders "
        "WHERE building_code=%s AND target_pane=%s AND installed_on IS NOT NULL LIMIT 1",
        (building_code, body.control_pane),
    ).fetchone()
    if retrofitted_control:
        raise DomainError(
            409,
            f"对照窗 {body.control_pane} 已由改造单 {retrofitted_control['code']} 改造，"
            "不能再作为空白对照登记新单",
        )
    # 对照窗正被另一张未签署评估占用时，仅放行 E13<->E14 式的对称互换：
    # 两张单互为对照、同时登记后进入串行排队，而不是互相占用同一个评估槽位。
    held_as_control = conn.execute(
        "SELECT r.code,r.target_pane,r.control_pane FROM retrofit_orders r "
        "LEFT JOIN followup_reports f ON f.order_code=r.code "
        "WHERE r.building_code=%s AND r.control_pane=%s AND f.order_code IS NULL",
        (building_code, body.control_pane),
    ).fetchall()
    for held in held_as_control:
        symmetric_swap = (
            held["target_pane"] == body.target_pane
            and held["control_pane"] == body.control_pane
        )
        if not symmetric_swap:
            raise DomainError(
                409,
                f"对照窗 {body.control_pane} 已被改造单 {held['code']} 占用且尚未签署，"
                "不能同时占用同一对照",
            )
    # 新目标窗已是另一张未签署单的对照时，同样只允许对称互换（互为对照配对）。
    held_as_target = conn.execute(
        "SELECT r.code,r.target_pane,r.control_pane FROM retrofit_orders r "
        "LEFT JOIN followup_reports f ON f.order_code=r.code "
        "WHERE r.building_code=%s AND r.control_pane=%s AND f.order_code IS NULL",
        (building_code, body.target_pane),
    ).fetchall()
    for held in held_as_target:
        symmetric_swap = (
            held["target_pane"] == body.control_pane
            and held["control_pane"] == body.target_pane
        )
        if not symmetric_swap:
            raise DomainError(
                409,
                f"目标窗 {body.target_pane} 正作为改造单 {held['code']} 的对照窗，"
                "不能在同一轮评估中同时改造",
            )
    conn.execute(
        "INSERT INTO retrofit_orders (code,building_code,target_pane,control_pane,screening_id,measure,purpose,opened_by) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
        (body.code, building_code, body.target_pane, body.control_pane, body.screening_id,
         body.measure.value, body.purpose, actor),
    )
    # 若与已登记的另一张单构成互为对照，建立排队配对并给出初始轮转状态。
    sync_building_queue(conn, building_code, actor=actor)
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
