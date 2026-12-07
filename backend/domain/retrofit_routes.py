"""Expose intervention scoping and field installation receipt submission."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain.control_queue import queue_item_view, sync_building_queue
from domain.retrofits import InstallationInput, OrderInput, open_order, order, record_installation

router = APIRouter(tags=["Retrofit interventions"])


@router.post("/buildings/{code}/retrofits", status_code=201)
def create(code: str, body: OrderInput, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        row = open_order(conn, code, body, actor["username"])
        queue = queue_item_view(conn, body.code)
        return {
            **row,
            "queue": queue,
            "queue_state": queue.get("queue_state"),
            "queue_reason": queue.get("reason"),
        }


@router.get("/retrofits/{code}")
def detail(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        row = order(conn, code)
        sync_building_queue(conn, row["building_code"])
        queue = queue_item_view(conn, code)
        return {
            **row,
            "queue": queue,
            "queue_state": queue.get("queue_state"),
            "queue_reason": queue.get("reason"),
        }


@router.post("/retrofits/{code}/installation")
def installed(code: str, body: InstallationInput, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return record_installation(conn, code, body, actor["username"])
