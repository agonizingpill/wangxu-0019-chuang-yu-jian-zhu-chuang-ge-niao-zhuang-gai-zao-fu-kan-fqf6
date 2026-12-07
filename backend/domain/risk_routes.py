"""Expose source history intake and worker-backed pane screens."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain.references import ReferenceSurvey, register_reference
from domain.screenings import ScreenInput, queue_screening, screening

router = APIRouter(tags=["Observation model"])


@router.post("/reference-surveys", status_code=201)
def add_reference(body: ReferenceSurvey, _actor=Depends(allow("admin"))):
    with transaction() as conn:
        return register_reference(conn, body)


@router.post("/panes/{code}/screenings", status_code=202)
def run_screening(code: str, body: ScreenInput, _actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return {"job": queue_screening(conn, code, body)}


@router.get("/panes/{code}/screenings/{screen_id}")
def inspect_screening(code: str, screen_id: int, _actor=Depends(allow())):
    with transaction() as conn:
        return screening(conn, code, screen_id)
