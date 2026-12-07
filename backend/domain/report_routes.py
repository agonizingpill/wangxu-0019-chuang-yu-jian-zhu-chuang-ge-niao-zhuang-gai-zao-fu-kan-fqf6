"""Expose certification and signed field-evidence retrieval."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain.reports import report, sign

router = APIRouter(tags=["Controlled follow-up"])


@router.post("/retrofits/{code}/follow-up", status_code=201)
def certify(code: str, actor=Depends(allow("admin"))):
    with transaction() as conn:
        return sign(conn, code, actor["username"])


@router.get("/retrofits/{code}/follow-up")
def read_report(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        return report(conn, code)
