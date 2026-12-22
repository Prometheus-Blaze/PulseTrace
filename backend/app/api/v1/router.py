from fastapi import APIRouter

from backend.app.api.v1 import (
    ai,
    analytics,
    audit,
    auth,
    benchmarks,
    changes,
    cmdb,
    experiments,
    faults,
    health,
    incidents,
    integrations,
    jobs,
    organization,
    platform,
    problems,
    processes,
    runbooks,
    scenarios,
    simulation,
    slos,
    telemetry,
)

api_v1_router = APIRouter(prefix="/api/v1")
api_v1_router.include_router(health.router)
api_v1_router.include_router(auth.router)
api_v1_router.include_router(organization.router)
api_v1_router.include_router(cmdb.router)
api_v1_router.include_router(processes.router)
api_v1_router.include_router(integrations.router)
api_v1_router.include_router(jobs.router)
api_v1_router.include_router(telemetry.router)
api_v1_router.include_router(audit.router)
api_v1_router.include_router(platform.router)
api_v1_router.include_router(simulation.router)
api_v1_router.include_router(faults.router)
api_v1_router.include_router(incidents.router)
api_v1_router.include_router(problems.router)
api_v1_router.include_router(changes.router)
api_v1_router.include_router(runbooks.router)
api_v1_router.include_router(slos.router)
api_v1_router.include_router(scenarios.router)
api_v1_router.include_router(benchmarks.router)
api_v1_router.include_router(analytics.router)
api_v1_router.include_router(experiments.router)
api_v1_router.include_router(ai.router)
