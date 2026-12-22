"""Locust load-test profile for PulseTrace Enterprise (requires optional `locust` install).

Usage (external/CI host with Locust installed):
    locust -f infra/load/locustfile.py --host http://127.0.0.1:8000 --users 20 --spawn-rate 4
"""

from __future__ import annotations

import os

from locust import HttpUser, between, task


class PulseTraceOperatorUser(HttpUser):
    wait_time = between(0.4, 1.2)

    def on_start(self) -> None:
        email = os.getenv("LOAD_TEST_EMAIL", "admin@northstar.example")
        password = os.getenv("LOAD_TEST_PASSWORD", "")
        if password:
            resp = self.client.post(
                "/api/v1/auth/login",
                json={"email_synthetic": email, "password": password},
                name="/api/v1/auth/login",
            )
            if resp.status_code == 200:
                tok = resp.json().get("access_token")
                if tok:
                    self.client.headers.update({"Authorization": f"Bearer {tok}"})

    @task(4)
    def health(self) -> None:
        self.client.get("/api/v1/health", name="/api/v1/health")

    @task(3)
    def telemetry_metrics(self) -> None:
        self.client.get("/api/v1/telemetry/metrics?window_minutes=15", name="/api/v1/telemetry/metrics")

    @task(2)
    def incidents(self) -> None:
        self.client.get("/api/v1/incidents", name="/api/v1/incidents")

    @task(1)
    def platform_health(self) -> None:
        self.client.get("/api/v1/platform/health", name="/api/v1/platform/health")
