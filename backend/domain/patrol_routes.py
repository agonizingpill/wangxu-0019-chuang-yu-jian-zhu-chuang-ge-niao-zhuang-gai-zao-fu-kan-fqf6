"""Expose inspector routes and checked surface observations."""
from fastapi import APIRouter, Depends, Query

from core.access import allow
from core.db import transaction
from domain.catalog import building
from domain.patrols import ObservationInput, RoundInput, observe, patrol_round, start_round

router = APIRouter(tags=["Patrol evidence"])


@router.post("/buildings/{code}/rounds", status_code=201)
def register(code: str, body: RoundInput, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return start_round(conn, code, body, actor["username"])


@router.get("/buildings/{code}/rounds")
def rounds(code: str, limit: int = Query(30, ge=1, le=100), _actor=Depends(allow())):
    with transaction() as conn:
        site = building(conn, code)
        found = conn.execute(
            "SELECT * FROM patrol_rounds WHERE building_code=%s ORDER BY survey_date DESC,band LIMIT %s", (code, limit),
        ).fetchall()
        return {"building": site, "rounds": found}


@router.post("/rounds/{code}/observations", status_code=201)
def put_observation(code: str, body: ObservationInput, _actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return observe(conn, code, body)


@router.get("/rounds/{code}")
def observation_sheet(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        header = patrol_round(conn, code)
        observations = conn.execute(
            "SELECT * FROM pane_observations WHERE round_code=%s ORDER BY pane_code", (code,),
        ).fetchall()
        return {**header, "observations": observations}
