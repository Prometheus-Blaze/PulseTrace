# PulseTrace Enterprise — Architecture Specification

## 1. Architectural Style & Guiding Principles

PulseTrace Enterprise uses a **modular-monolith control plane** (`backend/`) paired with **genuinely distributed simulated enterprise services** (`simulator/`), an **isolated telemetry ingestion & backend layer** (batched OpenTelemetry SDK + OTLP/HTTP JSON receiver + Prometheus/Tempo/Loki adapters behind `TelemetryStore`), **deterministic multi-signal analytics & RCA** (`analytics/`), **typed PulseQL DSL compiler & evidence-first AI assistant** (`ai/`), and an **isolated evaluation & benchmark harness** (`evaluation/`).

Key architectural rules:
- **Real distributed boundaries where it matters:** All 13 Northstar microservices run as independent OS processes (locally via selective `--group` startup) or containers (Docker Compose) communicating via HTTP and durable Integration Gateway messages with W3C `traceparent` propagation.
- **Per-service data ownership:** Each microservice owns exclusively its own tables (isolated SQLite WAL files locally, or dedicated PostgreSQL schemas `sim_<service>` in Postgres; see [ADR-007](docs/decisions/ADR-007-per-service-db-boundaries.md)).
- **No premature microservice sprawl in the control plane:** The PulseTrace backend stays one modular FastAPI application until scale or team ownership warrants splitting (see [ADR-001](docs/decisions/ADR-001-modular-monolith-backend.md)).
- **Lightweight durable async integration:** Uses per-service transactional outbox tables (`sim_outbox_events`) + HTTP `integration-gateway` with bounded retries, DLQ, and idempotent consumers instead of Kafka/RabbitMQ on hardware-constrained hosts (see [ADR-008](docs/decisions/ADR-008-lightweight-outbox-broker.md)).
- **Business context first:** Every technical CI (`microservice`, `database`, `api`, `queue`) links upward through typed CMDB edges to `business_service` and `business_process` records across all 4 workflows (O2C, P2P, R2R, M2P).
- **Strict isolation of ground truth:** Scenario fault records live in a separate subsystem boundary inaccessible to detection, RCA, and AI modules (see [ADR-005](docs/decisions/ADR-005-ground-truth-isolation.md)).
- **Dual-database portability:** SQLAlchemy 2.0 + Alembic target PostgreSQL in Docker/production and SQLite WAL locally when Docker/PostgreSQL are unavailable (see [ADR-002](docs/decisions/ADR-002-dual-db-postgresql-sqlite.md)).

## 2. System Architecture Diagram

```mermaid
flowchart TB
    subgraph Client["Enterprise Browser Workspace (React + TS + Vite)"]
        UI["Auth/RBAC | Command Centre | Simulation & 68 Scenarios | Observability | Topology | Processes | Incidents | Problems | Changes | Runbooks | PulseQL AI | Analytics & SLOs"]
    end

    subgraph ControlPlane["PulseTrace Backend (FastAPI Modular Monolith :8000)"]
        API["REST API v1 + 11-Role Scrypt RBAC + Audit Log + CSV Export"]
        CMDB["CMDB Service (Directed Graph & BFS Traversal)"]
        PROC["Business Process & Transaction Correlation Service"]
        ITSM["Governance Services (Problems, Changes, Allowlisted Runbooks, SLOs)"]
        AUDIT["Append-Only Audit Service"]
        TS_IFACE["TelemetryStore + OTLP/HTTP JSON Normalizer"]
        AN_STUB["Multi-Signal EWMA Detector & Self-Time RCA (analytics/)"]
        AI_STUB["PulseQL v1.0 Allowlist Compiler & AI Assistant (ai/)"]
    end

    subgraph Data["Control-Plane Data Stores"]
        DB["PostgreSQL (Docker) / SQLite WAL (Local)"]
        PROM["Prometheus (Metrics - Phase 2)"]
        TEMPO["Grafana Tempo (Traces - Phase 2)"]
        LOKI["Grafana Loki (Logs - Phase 2)"]
    end

    subgraph Simulator["Northstar Industrial Group (Real Multi-Service HTTP Slice)"]
        GW["api_gateway :8101"]
        ORD["order_service :8102"]
        INV["inventory_service :8103"]
        PAY["payment_service :8104"]
        WH["warehouse_service :8105"]
        FIN["finance_service :8106"]
        SIMDB["Simulator Transactional DB (Order/Stock/Pay/Ship/Inv)"]
    end

    subgraph Telemetry["Telemetry Ingestion"]
        OTEL["OTel Collector :4318 (Docker / Phase 2)"]
    end

    subgraph Eval["Evaluation Subsystem (Isolated - Phase 3/9)"]
        GT["Ground-Truth Store (No read path from Analytics/AI)"]
    end

    UI -->|"HTTP JSON /api/v1/*"| API
    API --> CMDB
    API --> PROC
    API --> AUDIT
    API --> TS_IFACE
    CMDB --> DB
    PROC --> DB
    AUDIT --> DB
    TS_IFACE -->|"local mode"| DB
    TS_IFACE -.->|"otlp/docker mode"| PROM
    TS_IFACE -.->|"otlp/docker mode"| TEMPO
    TS_IFACE -.->|"otlp/docker mode"| LOKI

    GW -->|"HTTP + traceparent"| ORD
    GW -->|"HTTP + traceparent"| INV
    GW -->|"HTTP + traceparent"| PAY
    GW -->|"HTTP + traceparent"| WH
    GW -->|"HTTP + traceparent"| FIN
    ORD --> SIMDB
    INV --> SIMDB
    PAY --> SIMDB
    WH --> SIMDB
    FIN --> SIMDB

    GW -->|"Stage events & spans"| API
    GW -.->|"OTLP HTTP (Phase 2)"| OTEL
    ORD -.->|"OTLP HTTP (Phase 2)"| OTEL
    OTEL -.-> PROM
    OTEL -.-> TEMPO
    OTEL -.-> LOKI

    AN_STUB --> DB
    AN_STUB --> TS_IFACE
    AI_STUB --> AN_STUB
    EVAL_LINK["Benchmark Runner"] -.-> GT
```

## 3. Order-to-Cash Vertical Slice Data Flow (Phase 1a)

```mermaid
sequenceDiagram
    participant Gen as Traffic Generator
    participant GW as api_gateway :8101
    participant ORD as order_service :8102
    participant INV as inventory_service :8103
    participant PAY as payment_service :8104
    participant WH as warehouse_service :8105
    participant FIN as finance_service :8106
    participant PT as PulseTrace Backend :8000

    Gen->>GW: POST /orders (customer_ref, items, idempotency_key)
    Note over GW: Creates root OTel span & W3C traceparent<br/>Generates business order_id & correlation_id
    GW->>PT: Record stage: CUSTOMER_ORDER (trace_id)
    GW->>ORD: POST /orders/validate (traceparent)
    ORD-->>GW: validated order + totals
    GW->>PT: Record stage: ORDER_VALIDATION
    GW->>INV: POST /reservations (traceparent)
    INV-->>GW: reservation_id (atomic stock check)
    GW->>PT: Record stage: INVENTORY_RESERVATION
    GW->>PAY: POST /payments/authorize (traceparent, idempotency_key)
    PAY-->>GW: payment_id (AUTHORIZED)
    GW->>PAY: POST /payments/{id}/capture (traceparent)
    PAY-->>GW: CAPTURED
    GW->>PT: Record stage: PAYMENT_AUTH & PAYMENT_CAPTURE
    GW->>WH: POST /shipments (traceparent)
    WH-->>GW: shipment_id (DISPATCHED)
    GW->>PT: Record stage: WAREHOUSE_FULFILMENT & SHIPMENT
    GW->>FIN: POST /invoices (traceparent)
    FIN-->>GW: invoice_id + journal_entry_id (RECONCILED)
    GW->>PT: Record stage: INVOICE_GENERATION & ACCOUNTING_RECONCILIATION
    GW->>ORD: PATCH /orders/{id}/status (COMPLETED)
    GW-->>Gen: 201 Created (order_id, invoice_id, shipment_id, payment_id, trace_id)
```

If stock is insufficient or payment is declined, `api_gateway` compensates (releases any reservation if payment fails), marks the order `FAILED`, records the exact failing stage event and failure reason in PulseTrace, and preserves the full `trace_id` for investigation.

## 4. Trust Boundaries

1. **Browser ↔ Control Plane API:** All inputs validated with Pydantic v2. Zero DB/LLM secrets sent to browser. CORS restricted to configured origins.
2. **Control Plane ↔ Telemetry Backends:** Accessed exclusively through `TelemetryStore` adapter (`backend/app/adapters/telemetry_store.py`). Raw queries are never exposed to the browser.
3. **Control Plane ↔ Simulator:** Separate databases (`pulsetrace.db` vs `northstar_sim.db` locally; separate DB schemas/databases in Postgres). Fault injection disabled by default and guarded by environment flags.
4. **Analytics / AI ↔ Ground Truth:** Strictly one-way write from Scenario Lab runner into `evaluation/`; zero runtime import or query path from `analytics/` or `ai/`.
5. **External OpenTelemetry Sources (Phase 3):** Native OTLP/HTTP `application/x-protobuf` and `application/json` ingestion across **Traces, Metrics, and Logs** (`POST /api/v1/telemetry/otlp/v1/{traces,metrics,logs}`) with generic incident detection verified via standalone `opentelemetry-sdk` (`scripts/independent_otel_app.py`).
6. **Multi-Tenant Security & Audit Integrity (Phase 3):** Tenant resolution (`backend/app/api/deps.py`) rejects cross-organization header spoofing (`HTTP 403`), locks initial admin bootstrap atomically, enforces login rate limiting (`HTTP 429`), supports password/session rotation, and signs audit records with a SHA-256 hash chain verified by `GET /api/v1/audit/verify`.
7. **Benchmark v2 & CI/CD (Phase 3):** Stratified `101`-case generalization benchmark across `dev`/`calibration`/`held_out_test` splits (`evaluation/benchmark_v2.py`), 4 detection strategies, 4 progressive RCA ablation tiers (`analytics/rca.py`), Docker Compose deployment profiles (`infra/docker/docker-compose.yml`), and GitHub Actions CI + PostgreSQL 16 service workflow (`.github/workflows/ci.yml`). See `docs/diagrams.md`, `docs/deployment.md`, `docs/methodology.md`, and `SECURITY_REVIEW.md`.

## 5. Key Technical Risks & Mitigations

| Risk | Impact | Mitigation |
| --- | --- | --- |
| No Docker / PostgreSQL on current dev host (8 GB RAM) | Cannot run full Compose/Tempo/Loki/Prometheus stack locally right now | Dual DB support (ADR-002), lightweight multi-process local runner (ADR-006), explicit honesty in docs; Docker Compose configs ready for Docker-enabled hosts. |
| Low available host RAM (~480 MB free during initial check) | Running 7+ Uvicorn workers concurrently could cause swapping | Lean dependency set (no pandas/torch/grpcio), small SQLite pools, automatic process cleanup in tests, `--minimal` and sequential verification options. |
| SQLite vs PostgreSQL SQL dialect differences | Queries passing on SQLite may fail on Postgres | Pure SQLAlchemy 2.0 Core/ORM queries, Alembic migrations with portable types (`String`, `Text`, `JSON`, `DateTime(timezone=True)`, `Integer`, `Float`), avoid dialect-specific SQL outside explicit checks. |
| Benchmark / ground-truth leakage | Inflated fake RCA accuracy | Separate DB tables/store and automated static boundary check in Phase 3/9 (ADR-005). |
| LLM prompt injection / unsafe SQL | Security vulnerability in Phase 7 | Closed typed PulseQL AST with depth <= 5, allowlisted fields, bound SQL parameters, read-only role, >=15 security tests (ADR-004). |
