# PulseTrace Enterprise — Architecture & Engineering Diagrams

## 1. System Architecture & Component Boundaries

```mermaid
flowchart LR
    subgraph External["External OpenTelemetry Sources"]
        SDK["Independent OTel SDK App / Collector"]
        SIM["13 Northstar Simulated FastAPI Services (:8101-:8113)"]
    end

    subgraph ControlPlane["PulseTrace FastAPI Control Plane (:8000)"]
        OTLP["OTLP/HTTP Adapter (Traces, Metrics, Logs)"]
        RBAC["Auth & 11-Role Tenant-Isolated RBAC"]
        DET["Multi-Signal Detector (MAD-EWMA + Async/Job)"]
        RCA["Explainable Multi-Signal RCA Engine"]
        EVAL["Ground-Truth Isolated Evaluator & Benchmark v2"]
        PQL["PulseQL Typed DSL Compiler & AI Assistant"]
        GOV["ITSM & Governance (Incidents, Problems, Changes, Runbooks, SLOs)"]
    end

    subgraph Persistence["Storage Layer"]
        DB[("PostgreSQL 16 (CI/Prod) or SQLite WAL (Local)")]
        AUDIT[("SHA-256 Hash-Chained Audit Log")]
    end

    subgraph UI["Enterprise React + TypeScript Frontend (:5173 / :8080)"]
        REACT["16 Enterprise Workspaces + SSE Streaming"]
    end

    SDK -->|"Protobuf / JSON OTLP"| OTLP
    SIM -->|"Batched OTLP + Outbox Events"| OTLP
    OTLP --> DB
    OTLP --> DET
    DET --> GOV
    RCA --> GOV
    EVAL -.->|"Reads after diagnosis only"| DB
    PQL -->|"Parameterized Read-Only Core SQL"| DB
    GOV --> DB
    GOV --> AUDIT
    REACT -->|"Bearer Auth + SSE"| RBAC
    RBAC --> GOV
    RBAC --> PQL
```

## 2. End-to-End Telemetry & Investigation Data Flow

```mermaid
sequenceDiagram
    participant Caller as Northstar Order-to-Cash / OTel App
    participant Svc as Target Service (payment-service)
    participant OTLP as OTLP Receiver (/otlp/v1/*)
    participant Det as Multi-Signal Detector
    participant RCA as Explainable RCA Engine
    participant Eval as Experiment Evaluator

    Caller->>Svc: W3C traceparent + business tx
    Svc-->>OTLP: Span (duration_ms, db.fault_delay_ms) + Logs + Metrics
    OTLP->>Det: Persists normalized telemetry
    Det->>Det: Check min_independent_traces >= 2 & MAD-EWMA
    Det->>RCA: Create Deduplicated Alert & Incident
    RCA->>RCA: Compute trace self-time, leaf errors, process impact
    Note over Det,RCA: Strictly zero read access to EvaluationGroundTruth
    Eval->>Eval: Compare Top-1/Top-3 vs Ground Truth + 2 Healthy Windows
```

## 3. PulseQL Deterministic Compiler & AI Safety Pipeline

```mermaid
flowchart LR
    NL["Natural Language / User Query"] --> PROV["AI Provider (OpenAI Adapter or Disabled Non-LLM Mapper)"]
    PROV --> SPEC["JSON PulseQLQuerySpec"]
    PARSER["PulseQL Recursive-Descent Parser"] --> SPEC
    SPEC --> PYD["Pydantic Schema & Depth <= 5 Guard"]
    PYD --> POLICY["Closed 15-Entity & Column Allowlist + Type Coercion"]
    POLICY --> CORE["SQLAlchemy Core Parameterized Bind Query"]
    CORE --> EXEC["Read-Only Execution (Row Cap <= 500, Timeout)"]
    EXEC --> AUDITLOG["PulseQLAuditLog (EXECUTED / BLOCKED)"]
    EXEC --> SYNTH["Evidence-First Assistant + Human Approval Proposal"]
```

## 4. Enterprise Governance & Incident Lifecycle Workflow

```mermaid
flowchart LR
    ALT["Deduplicated Alert"] --> NEW["New"]
    NEW --> ACK["Acknowledged"]
    ACK --> TRI["Triaged"]
    TRI --> ASG["Assigned"]
    ASG --> INV["Investigating"]
    INV --> MIT["Mitigating (Allowlisted Runbook / Approval)"]
    MIT --> MON["Monitoring"]
    MON --> RES["Resolved (2 Healthy Windows)"]
    RES --> CLS["Closed"]
    INV -.-> PRB["Problem Record (Recurring Root Cause)"]
    INV -.-> CHG["Change Request (90m Hypothesis Link)"]
```

## 5. Multi-Profile Container Deployment Topology

```mermaid
flowchart TD
    NGINX["Frontend Nginx (:8080) -> /api proxy"] --> BE["pulsetrace-backend (:8000, core)"]
    BE --> PG[("PostgreSQL 16 (core)")]
    SIM["13 Microservices (simulator profile)"] --> PG
    SIM --> BE
    OTEL["OTel Collector (:4317/:4318, observability profile)"] --> PROM["Prometheus (:9090)"]
    OTEL --> TEMPO["Tempo (:3200)"]
    OTEL --> LOKI["Loki (:3100)"]
```
