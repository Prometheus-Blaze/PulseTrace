from fastapi.testclient import TestClient


def test_cmdb_graph_and_transitive_dependency_traversal(client: TestClient) -> None:
    graph = client.get("/api/v1/cmdb/graph")
    assert graph.status_code == 200
    body = graph.json()
    assert len(body["nodes"]) >= 12
    assert len(body["edges"]) >= 15

    # Database degradation must trace upstream to business services and Order-to-Cash process.
    deps = client.get("/api/v1/cmdb/items/northstar-erp-db/dependencies")
    assert deps.status_code == 200
    upstream_keys = {item["ci_key"] for item in deps.json()["upstream"]}
    assert "order-service" in upstream_keys
    assert "payment-service" in upstream_keys
    assert "svc-digital-commerce" in upstream_keys
    assert "proc-order-to-cash" in upstream_keys
    assert deps.json()["downstream"] == []


def test_create_config_item_writes_audit_and_rejects_duplicate(client: TestClient) -> None:
    payload = {
        "ci_key": "notification-service",
        "name": "Notification Service",
        "ci_type": "microservice",
        "layer": "application",
        "criticality": "medium",
    }
    created = client.post("/api/v1/cmdb/items", json=payload)
    assert created.status_code == 201
    assert created.json()["ci_key"] == "notification-service"

    dup = client.post("/api/v1/cmdb/items", json=payload)
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "CONFLICT"

    audit = client.get("/api/v1/audit/events?action=cmdb.config_item.created")
    assert audit.status_code == 200
    assert any(ev["resource_id"] == "notification-service" for ev in audit.json())
