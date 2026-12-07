"""Mount the catalog, patrol, screening, intervention, queue and follow-up APIs."""
from fastapi import APIRouter

from domain import (
    patrol_routes,
    queue_routes,
    report_routes,
    retrofit_routes,
    risk_routes,
    site_routes,
)

router = APIRouter()
for section in (
    site_routes,
    patrol_routes,
    risk_routes,
    retrofit_routes,
    report_routes,
    queue_routes,
):
    router.include_router(section.router)
