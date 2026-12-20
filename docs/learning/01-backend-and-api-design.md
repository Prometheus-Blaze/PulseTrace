# Learning Guide 01 — Backend Architecture & API Design

## Layered Modular Monolith
Instead of placing SQL queries directly inside route handlers, `backend/app/` separates:
- **Transport (`api/v1/`):** Parses HTTP inputs via Pydantic v2 schemas and returns typed responses.
- **Domain (`services/`):** Enforces invariants (e.g., valid CMDB CI references, transaction stage transitions, atomic audit recording).
- **Adapter (`adapters/`):** Defines a `Protocol` (`TelemetryStore`) so changing from SQLite summaries to Prometheus/Tempo/Loki leaves routers untouched.
- **Persistence (`db/`):** SQLAlchemy 2.0 ORM definitions and session lifecycle.

## Consistent Error Envelope
Every failure (400, 404, 409, 422, 500) returns:
```json
{
  "error": {
    "code": "RESOURCE_NOT_FOUND",
    "message": "Config item 'foo' not found.",
    "details": {},
    "request_id": "req-..."
  }
}
```
Why? Clients write one predictable error parser, and unhandled 500s never leak stack traces or SQL strings to callers.

## Testability Trade-Off
Services take a `Session` parameter directly, making unit/API tests fast and deterministic with isolated temp databases.
