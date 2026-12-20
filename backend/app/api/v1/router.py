from fastapi import APIRouter

from backend.app.api.v1 import (
    audit,
    cmdb,
    health,
    integrations,
    jobs,
    organization,
    processes,
    telemetry,
)

api_v1_router = APIRouter(prefix="/api/v1")
api_v1_router.include_router(health.router)
api_v1_router.include_router(organization.router)
api_v1_router.include_router(cmdb.router)
api_v1_router.include_router(processes.router)
api_v1_router.include_router(integrations.router)
api_v1_router.include_router(jobs.router)
api_v1_router.include_router(telemetry.router)
api_v1_router.include_router(audit.router)
