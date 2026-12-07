"""Expose intervention scoping and field installation receipt submission."""
from fastapi import APIRouter, Depends

from core.access import allow
from core.db import transaction
from domain.retrofits import InstallationInput, OrderInput, open_order, order, record_installation

router = APIRouter(tags=["Retrofit interventions"])


@router.post("/buildings/{code}/retrofits", status_code=201)
def create(code: str, body: OrderInput, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return open_order(conn, code, body, actor["username"])


@router.get("/retrofits/{code}")
def detail(code: str, _actor=Depends(allow())):
    with transaction() as conn:
        return order(conn, code)


@router.post("/retrofits/{code}/installation")
def installed(code: str, body: InstallationInput, actor=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        return record_installation(conn, code, body, actor["username"])
