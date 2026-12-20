from fastapi.testclient import TestClient


def test_record_stage_events_and_search_by_multiple_business_ids(client: TestClient) -> None:
    trace_id = "0123456789abcdef0123456789abcdef"
    ev1 = client.post(
        "/api/v1/processes/events",
        json={
            "process_code": "ORDER_TO_CASH",
            "transaction_key": "O2C-ORD-TEST1",
            "stage_code": "CUSTOMER_ORDER",
            "ci_key": "api-gateway",
            "status": "SUCCEEDED",
            "transaction_status": "IN_PROGRESS",
            "order_id": "ORD-TEST1",
            "integration_message_id": "MSG-9001",
            "trace_id": trace_id,
            "customer_ref": "CUST-TEST",
            "amount_cents": 24500,
        },
    )
    assert ev1.status_code == 201

    ev2 = client.post(
        "/api/v1/processes/events",
        json={
            "process_code": "ORDER_TO_CASH",
            "transaction_key": "O2C-ORD-TEST1",
            "stage_code": "ACCOUNTING_RECONCILIATION",
            "ci_key": "finance-service",
            "status": "SUCCEEDED",
            "transaction_status": "COMPLETED",
            "invoice_id": "INV-7788",
            "payment_id": "PAY-5544",
            "shipment_id": "SHP-3322",
            "trace_id": trace_id,
            "duration_ms": 12.4,
            "message": "Reconciled.",
        },
    )
    assert ev2.status_code == 201
    detail = ev2.json()
    assert detail["status"] == "COMPLETED"
    assert len(detail["events"]) == 2

    for term in ("ORD-TEST1", "INV-7788", "PAY-5544", "SHP-3322", "MSG-9001", trace_id):
        found = client.get(f"/api/v1/transactions/search?q={term}")
        assert found.status_code == 200
        assert len(found.json()) == 1
        assert found.json()[0]["transaction_key"] == "O2C-ORD-TEST1"


def test_integration_messages_and_job_runs_apis(client: TestClient) -> None:
    msg_resp = client.post(
        "/api/v1/integrations/messages",
        json={
            "message_id": "MSG-INT-1",
            "correlation_id": "CORR-1",
            "trace_id": "11111111111111111111111111111111",
            "source_service": "procurement-service",
            "target_service": "notification-service",
            "event_type": "procurement.po_approved",
            "business_key": "PO-1001",
            "status": "DELIVERED",
            "attempt_count": 1,
            "payload_json": {"po_id": "PO-1001"},
        },
    )
    assert msg_resp.status_code == 201
    msgs = client.get("/api/v1/integrations/messages?business_key=PO-1001").json()
    assert len(msgs) == 1 and msgs[0]["status"] == "DELIVERED"

    job_resp = client.post(
        "/api/v1/jobs/runs",
        json={
            "job_run_id": "RUN-R2R-1",
            "job_code": "r2r_reconcile",
            "job_name": "Record-to-Report Reconciliation",
            "status": "SUCCEEDED",
            "duration_ms": 42.5,
            "summary_json": {"checked_accounts": 4},
        },
    )
    assert job_resp.status_code == 201
    runs = client.get("/api/v1/jobs/runs?job_code=r2r_reconcile").json()
    assert len(runs) == 1 and runs[0]["status"] == "SUCCEEDED"
