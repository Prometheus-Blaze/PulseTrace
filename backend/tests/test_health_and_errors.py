from fastapi.testclient import TestClient


def test_health_endpoint_and_correlation_headers(client: TestClient) -> None:
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["database_ready"] is True
    assert resp.headers.get("X-Request-ID")
    assert resp.headers.get("X-Trace-ID")


def test_organization_summary_returns_northstar(client: TestClient) -> None:
    resp = client.get("/api/v1/organizations/current")
    assert resp.status_code == 200
    data = resp.json()
    assert data["slug"] == "northstar-industrial"
    assert data["counts"]["business_units"] == 5
    assert data["counts"]["users"] == 11
    assert data["counts"]["business_processes"] == 4


def test_not_found_returns_standard_error_envelope(client: TestClient) -> None:
    resp = client.get("/api/v1/cmdb/items/nonexistent-ci/dependencies")
    assert resp.status_code == 404
    err = resp.json()["error"]
    assert err["code"] == "RESOURCE_NOT_FOUND"
    assert "nonexistent-ci" in err["message"]
    assert err["request_id"]


def test_validation_error_returns_standard_envelope(client: TestClient) -> None:
    resp = client.post(
        "/api/v1/cmdb/items",
        json={"ci_key": "INVALID KEY!", "name": "Bad", "ci_type": "api", "layer": "application"},
    )
    assert resp.status_code == 422
    err = resp.json()["error"]
    assert err["code"] == "VALIDATION_ERROR"
    assert isinstance(err["details"], list)
