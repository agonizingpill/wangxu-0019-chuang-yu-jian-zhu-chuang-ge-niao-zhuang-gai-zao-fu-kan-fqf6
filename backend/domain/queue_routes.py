"""Traceable mutual-control queue views.

These read models answer the three 回查 questions for every paired order:
why it is queued (``queue.reason`` / events), which pane is its current
control (``current_control`` with live retrofit state), and what its
follow-up result is (``follow_up`` / ``follow_up_result``).
"""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain.catalog import building
from domain.control_queue import (
    _event_view,
    get_queue_item,
    pair_views,
    queue_item_view,
    sync_building_queue,
    track_view,
)
from domain.retrofits import order

router = APIRouter(tags=["Mutual control queue"])


@router.get("/retrofits/{code}/queue")
@router.get("/retrofits/{code}/control-queue")
@router.get("/retrofits/{code}/queue-status")
@router.get("/retrofits/{code}/control-status")
def queue_status(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        row = order(conn, code)
        # 读取即轮转核查：轮到时重新检查对照窗是否已改造并落事件。
        sync_building_queue(conn, row["building_code"])
        return queue_item_view(conn, code)


@router.get("/retrofits/{code}/track")
def track(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        row = order(conn, code)
        sync_building_queue(conn, row["building_code"])
        return track_view(conn, code)


@router.get("/retrofits/{code}/queue/events")
def queue_events(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        order(conn, code)
        item = get_queue_item(conn, code)
        if item is None:
            return {"order_code": code, "mutual": False, "events": []}
        rows = conn.execute(
            "SELECT id, pair_id, order_code, event, reason_code, detail, actor, happened_at "
            "FROM control_queue_events WHERE pair_id = %s ORDER BY id",
            (item["pair_id"],),
        ).fetchall()
        return {
            "order_code": code,
            "pair_id": item["pair_id"],
            "events": [_event_view(row) for row in rows],
        }


@router.get("/buildings/{code}/control-queue")
def building_control_queue(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        building(conn, code)
        sync_building_queue(conn, code)
        return {"building_code": code, "pairs": pair_views(conn, code)}


@router.post("/retrofits/{code}/queue/recheck")
def recheck_queue(code: str, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        row = order(conn, code)
        sync_building_queue(conn, row["building_code"], actor=actor["username"])
        return queue_item_view(conn, code)
