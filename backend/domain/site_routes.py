"""Expose building and baseline facade measurements."""
from fastapi import APIRouter, Depends, Query

from core.access import allow
from core.db import transaction
from domain.catalog import BuildingInput, PaneInput, building, pane, register_building, register_pane

router = APIRouter(tags=["Facade catalog"])


@router.post("/buildings", status_code=201)
def create_building(body: BuildingInput, _actor=Depends(allow("admin"))):
    with transaction() as conn:
        return register_building(conn, body)


@router.post("/panes", status_code=201)
def create_pane(body: PaneInput, _actor=Depends(allow("admin", "operator"))):
    with transaction() as conn:
        return register_pane(conn, body)


@router.get("/buildings/{code}/panes")
def facade_inventory(code: str, limit: int = Query(30, ge=1, le=100), _actor=Depends(allow())):
    with transaction() as conn:
        site = building(conn, code)
        panes = conn.execute(
            "SELECT * FROM facade_panes WHERE building_code=%s ORDER BY facade,code LIMIT %s", (code, limit),
        ).fetchall()
        return {"building": site, "panes": panes}


@router.get("/panes/{code}")
def pane_detail(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        return pane(conn, code)
