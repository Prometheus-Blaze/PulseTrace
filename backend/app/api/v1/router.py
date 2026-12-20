from fastapi import APIRouter

from backend.app.api.v1 import (
    audit,
    cmdb,
    experiments,
    faults,
    health,
    incidents,
    integrations,
    jobs,
    organization,
    processes,
    simulation,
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
api_v1_router.include_router(simulation.router)
api_v1_router.include_router(faults.router)
api_v1_router.include_router(incidents.router)
api_v1_router.include_router(experiments.router)
