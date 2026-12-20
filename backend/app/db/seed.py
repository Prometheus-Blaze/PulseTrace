"""Idempotent deterministic seed for the fictional Northstar Industrial Group."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.db.models import (
    AuditEvent,
    BusinessProcess,
    BusinessUnit,
    CIRelationship,
    ConfigItem,
    Organization,
    ProcessStage,
    Team,
    User,
)
from backend.app.services.governance_seed import seed_governance_baseline

NORTHSTAR_SLUG = "northstar-industrial"

BUSINESS_UNITS = [
    ("COMMERCE", "Northstar Commerce", "Global", "Digital storefronts, orders, and payments"),
    ("MANUFACTURING", "Northstar Manufacturing", "EU-Central", "Production plants and MES"),
    ("SUPPLY_CHAIN", "Northstar Supply Chain", "NA-East", "Warehousing, inventory, and logistics"),
    ("FINANCE", "Northstar Finance", "Global", "Invoicing, ledger, and financial close"),
    ("CORPORATE", "Northstar Corporate Services", "Global", "IAM, analytics, and platform ops"),
]

TEAMS = [
    ("platform-sre", "Platform & SRE", "CORPORATE", "sre-oncall@northstar.example"),
    ("commerce-eng", "Commerce Engineering", "COMMERCE", "commerce-oncall@northstar.example"),
    ("payments-eng", "Payments Platform", "COMMERCE", "payments-oncall@northstar.example"),
    ("warehouse-ops", "Warehouse & Logistics Ops", "SUPPLY_CHAIN", "wms-oncall@northstar.example"),
    ("finance-sys", "Finance Systems", "FINANCE", "fin-sys-oncall@northstar.example"),
    ("dba-team", "Database Engineering", "CORPORATE", "dba-oncall@northstar.example"),
    ("integration-team", "Integration & Middleware", "CORPORATE", "intg-oncall@northstar.example"),
    ("manufacturing-eng", "Manufacturing & MES", "MANUFACTURING", "mes-oncall@northstar.example"),
]

# All 11 organisational roles (strictly synthetic identities, no passwords in Phase 0/1)
USERS = [
    ("admin@northstar.example", "Elena Vance", "Enterprise Administrator", "platform-sre"),
    ("ops@northstar.example", "Marcus Chen", "Platform Operations Engineer", "platform-sre"),
    ("sre@northstar.example", "Priya Nair", "SRE Engineer", "platform-sre"),
    ("ic@northstar.example", "Devon Brooks", "Incident Commander", "platform-sre"),
    ("app-owner@northstar.example", "Sofia Morales", "Application Owner", "commerce-eng"),
    ("dba@northstar.example", "Tomasz Kowalski", "Database Administrator", "dba-team"),
    ("intg@northstar.example", "Hana Sato", "Integration Analyst", "integration-team"),
    ("bpo@northstar.example", "Claire Bennett", "Business Process Owner", "finance-sys"),
    ("change@northstar.example", "Arjun Mehta", "Change Manager", "platform-sre"),
    ("audit@northstar.example", "Nadia Al-Mansoor", "Compliance Auditor", "platform-sre"),
    ("exec@northstar.example", "David Lindqvist", "Executive Read-Only User", "platform-sre"),
]

# (ci_key, name, ci_type, layer, criticality, owner_team_code, bu_code, endpoint_url, metadata)
CONFIG_ITEMS = [
    (
        "proc-order-to-cash",
        "Order-to-Cash Process",
        "business_process",
        "business",
        "critical",
        "commerce-eng",
        "COMMERCE",
        None,
        {"template": "O2C", "live": True},
    ),
    (
        "proc-procure-to-pay",
        "Procure-to-Pay Process",
        "business_process",
        "business",
        "high",
        "warehouse-ops",
        "SUPPLY_CHAIN",
        None,
        {"template": "P2P", "live": True},
    ),
    (
        "proc-record-to-report",
        "Record-to-Report Process",
        "business_process",
        "business",
        "critical",
        "finance-sys",
        "FINANCE",
        None,
        {"template": "R2R", "live": True},
    ),
    (
        "proc-plan-to-produce",
        "Plan-to-Produce Process",
        "business_process",
        "business",
        "high",
        "manufacturing-eng",
        "MANUFACTURING",
        None,
        {"template": "M2P", "live": True},
    ),
    (
        "svc-digital-commerce",
        "Digital Commerce Service",
        "business_service",
        "business",
        "critical",
        "commerce-eng",
        "COMMERCE",
        None,
        {"slo_availability_pct": 99.9},
    ),
    (
        "svc-fulfilment",
        "Order Fulfilment & Supply Service",
        "business_service",
        "business",
        "high",
        "warehouse-ops",
        "SUPPLY_CHAIN",
        None,
        {"slo_availability_pct": 99.5},
    ),
    (
        "svc-financial-billing",
        "Financial Billing, Ledger & Close",
        "business_service",
        "business",
        "critical",
        "finance-sys",
        "FINANCE",
        None,
        {"slo_availability_pct": 99.9},
    ),
    (
        "svc-production-ops",
        "Manufacturing & Production Ops",
        "business_service",
        "business",
        "high",
        "manufacturing-eng",
        "MANUFACTURING",
        None,
        {"slo_availability_pct": 99.5},
    ),
    (
        "customer-portal",
        "Northstar Customer Portal",
        "application",
        "application",
        "high",
        "commerce-eng",
        "COMMERCE",
        "http://127.0.0.1:8107",
        {"port": 8107, "slice": "phase-1b"},
    ),
    (
        "api-gateway",
        "Northstar API Gateway",
        "api",
        "application",
        "critical",
        "platform-sre",
        "COMMERCE",
        "http://127.0.0.1:8101",
        {"port": 8101, "slice": "phase-1a"},
    ),
    (
        "order-service",
        "Order Management Service",
        "microservice",
        "application",
        "critical",
        "commerce-eng",
        "COMMERCE",
        "http://127.0.0.1:8102",
        {"port": 8102, "slice": "phase-1a"},
    ),
    (
        "inventory-service",
        "Inventory Management Service",
        "microservice",
        "application",
        "high",
        "warehouse-ops",
        "SUPPLY_CHAIN",
        "http://127.0.0.1:8103",
        {"port": 8103, "slice": "phase-1a"},
    ),
    (
        "payment-service",
        "Payment Service",
        "microservice",
        "application",
        "critical",
        "payments-eng",
        "COMMERCE",
        "http://127.0.0.1:8104",
        {"port": 8104, "slice": "phase-1a"},
    ),
    (
        "warehouse-service",
        "Warehouse Management Service",
        "microservice",
        "application",
        "high",
        "warehouse-ops",
        "SUPPLY_CHAIN",
        "http://127.0.0.1:8105",
        {"port": 8105, "slice": "phase-1a"},
    ),
    (
        "finance-service",
        "Finance & Accounting Service",
        "microservice",
        "application",
        "critical",
        "finance-sys",
        "FINANCE",
        "http://127.0.0.1:8106",
        {"port": 8106, "slice": "phase-1a"},
    ),
    (
        "procurement-service",
        "Procurement & Sourcing Service",
        "microservice",
        "application",
        "high",
        "warehouse-ops",
        "SUPPLY_CHAIN",
        "http://127.0.0.1:8108",
        {"port": 8108, "slice": "phase-1b"},
    ),
    (
        "integration-gateway",
        "Integration Gateway & Outbox Bus",
        "queue",
        "integration",
        "critical",
        "integration-team",
        "CORPORATE",
        "http://127.0.0.1:8109",
        {"port": 8109, "slice": "phase-1b"},
    ),
    (
        "notification-service",
        "Notification Service",
        "microservice",
        "application",
        "medium",
        "integration-team",
        "CORPORATE",
        "http://127.0.0.1:8110",
        {"port": 8110, "slice": "phase-1b"},
    ),
    (
        "job-scheduler",
        "Scheduled Job Processor",
        "microservice",
        "application",
        "high",
        "platform-sre",
        "CORPORATE",
        "http://127.0.0.1:8111",
        {"port": 8111, "slice": "phase-1b"},
    ),
    (
        "analytics-service",
        "Analytics & Reporting Service",
        "microservice",
        "application",
        "medium",
        "platform-sre",
        "CORPORATE",
        "http://127.0.0.1:8112",
        {"port": 8112, "slice": "phase-1b"},
    ),
    (
        "manufacturing-service",
        "Manufacturing & Production Service",
        "microservice",
        "application",
        "high",
        "manufacturing-eng",
        "MANUFACTURING",
        "http://127.0.0.1:8113",
        {"port": 8113, "slice": "phase-1b"},
    ),
    (
        "northstar-erp-db",
        "Northstar Transactional Database Boundary",
        "database",
        "data",
        "critical",
        "dba-team",
        "CORPORATE",
        None,
        {
            "engine_docker": "PostgreSQL 16 (per-service schemas)",
            "engine_local": "Isolated SQLite WAL",
        },
    ),
    (
        "ext-payment-provider",
        "Simulated External Payment Gateway",
        "external_integration",
        "integration",
        "critical",
        "payments-eng",
        "COMMERCE",
        None,
        {"simulated": True},
    ),
    (
        "ext-supplier-edi",
        "Simulated Supplier EDI Endpoint",
        "external_integration",
        "integration",
        "high",
        "integration-team",
        "SUPPLY_CHAIN",
        None,
        {"simulated": True},
    ),
]

# Directed: (source_ci_key, target_ci_key, relationship_type, criticality)
RELATIONSHIPS = [
    ("proc-order-to-cash", "svc-digital-commerce", "depends_on", "critical"),
    ("proc-order-to-cash", "svc-fulfilment", "depends_on", "high"),
    ("proc-order-to-cash", "svc-financial-billing", "depends_on", "critical"),
    ("proc-procure-to-pay", "svc-fulfilment", "depends_on", "high"),
    ("proc-procure-to-pay", "svc-financial-billing", "depends_on", "high"),
    ("proc-record-to-report", "svc-financial-billing", "depends_on", "critical"),
    ("proc-plan-to-produce", "svc-production-ops", "depends_on", "high"),
    ("proc-plan-to-produce", "svc-fulfilment", "depends_on", "high"),
    ("proc-plan-to-produce", "svc-financial-billing", "depends_on", "high"),
    ("svc-digital-commerce", "customer-portal", "served_by", "high"),
    ("svc-digital-commerce", "api-gateway", "served_by", "critical"),
    ("svc-digital-commerce", "order-service", "served_by", "critical"),
    ("svc-digital-commerce", "payment-service", "served_by", "critical"),
    ("svc-fulfilment", "inventory-service", "served_by", "high"),
    ("svc-fulfilment", "warehouse-service", "served_by", "high"),
    ("svc-fulfilment", "procurement-service", "served_by", "high"),
    ("svc-financial-billing", "finance-service", "served_by", "critical"),
    ("svc-financial-billing", "job-scheduler", "served_by", "high"),
    ("svc-financial-billing", "analytics-service", "served_by", "medium"),
    ("svc-production-ops", "manufacturing-service", "served_by", "high"),
    ("customer-portal", "api-gateway", "calls_http", "high"),
    ("customer-portal", "notification-service", "calls_http", "medium"),
    ("api-gateway", "order-service", "calls_http", "critical"),
    ("api-gateway", "inventory-service", "calls_http", "high"),
    ("api-gateway", "payment-service", "calls_http", "critical"),
    ("api-gateway", "warehouse-service", "calls_http", "high"),
    ("api-gateway", "finance-service", "calls_http", "critical"),
    ("api-gateway", "integration-gateway", "publishes_async", "high"),
    ("procurement-service", "warehouse-service", "calls_http", "high"),
    ("procurement-service", "inventory-service", "calls_http", "high"),
    ("procurement-service", "finance-service", "calls_http", "high"),
    ("procurement-service", "payment-service", "calls_http", "high"),
    ("procurement-service", "integration-gateway", "publishes_async", "high"),
    ("procurement-service", "ext-supplier-edi", "calls_external", "medium"),
    ("manufacturing-service", "inventory-service", "calls_http", "high"),
    ("manufacturing-service", "finance-service", "calls_http", "high"),
    ("manufacturing-service", "integration-gateway", "publishes_async", "high"),
    ("job-scheduler", "finance-service", "calls_http", "high"),
    ("job-scheduler", "integration-gateway", "calls_http", "high"),
    ("analytics-service", "finance-service", "calls_http", "medium"),
    ("analytics-service", "order-service", "calls_http", "medium"),
    ("integration-gateway", "notification-service", "delivers_async", "high"),
    ("order-service", "northstar-erp-db", "uses_database", "critical"),
    ("inventory-service", "northstar-erp-db", "uses_database", "high"),
    ("payment-service", "northstar-erp-db", "uses_database", "critical"),
    ("payment-service", "ext-payment-provider", "calls_external", "critical"),
    ("warehouse-service", "northstar-erp-db", "uses_database", "high"),
    ("finance-service", "northstar-erp-db", "uses_database", "critical"),
    ("procurement-service", "northstar-erp-db", "uses_database", "high"),
    ("manufacturing-service", "northstar-erp-db", "uses_database", "high"),
]

PROCESS_DEFINITIONS = [
    {
        "code": "ORDER_TO_CASH",
        "name": "Order-to-Cash",
        "template_type": "O2C",
        "bu_code": "COMMERCE",
        "team_code": "commerce-eng",
        "description": (
            "End-to-end customer order intake, validation, reservation, payment, "
            "fulfilment, invoicing, ledger reconciliation, and notification."
        ),
        "is_live": True,
        "sla_target_seconds": 30,
        "stages": [
            (
                1,
                "CUSTOMER_ORDER",
                "Customer Order",
                "customer-portal",
                "Order submitted via Customer Portal / API Gateway.",
            ),
            (
                2,
                "ORDER_VALIDATION",
                "Order Validation",
                "order-service",
                "Schema, SKU, and total validation.",
            ),
            (
                3,
                "INVENTORY_RESERVATION",
                "Inventory Reservation",
                "inventory-service",
                "Atomic stock reservation.",
            ),
            (
                4,
                "PAYMENT_AUTHORIZATION",
                "Payment Authorization",
                "payment-service",
                "Idempotent auth hold.",
            ),
            (
                5,
                "PAYMENT_CAPTURE",
                "Payment Capture",
                "payment-service",
                "Funds capture confirmation.",
            ),
            (
                6,
                "WAREHOUSE_FULFILMENT",
                "Warehouse Fulfilment",
                "warehouse-service",
                "Pick and pack task created.",
            ),
            (7, "SHIPMENT", "Shipment", "warehouse-service", "Carrier dispatch assigned."),
            (
                8,
                "INVOICE_GENERATION",
                "Invoice Generation",
                "finance-service",
                "Customer invoice issued.",
            ),
            (
                9,
                "ACCOUNTING_RECONCILIATION",
                "Accounting Reconciliation",
                "finance-service",
                "Ledger journal entry balanced.",
            ),
        ],
    },
    {
        "code": "PROCURE_TO_PAY",
        "name": "Procure-to-Pay",
        "template_type": "P2P",
        "bu_code": "SUPPLY_CHAIN",
        "team_code": "warehouse-ops",
        "description": (
            "Requisition, PO approval, supplier PO issuance, goods receipt, supplier invoice, "
            "three-way match, AP payable, supplier settlement, and ledger posting."
        ),
        "is_live": True,
        "sla_target_seconds": 300,
        "stages": [
            (
                1,
                "REQUISITION",
                "Purchase Requisition",
                "procurement-service",
                "Purchase requisition submitted.",
            ),
            (
                2,
                "PO_APPROVAL",
                "PO Approval",
                "procurement-service",
                "Manager / budget approval verified.",
            ),
            (
                3,
                "SUPPLIER_PO",
                "Supplier Purchase Order",
                "procurement-service",
                "Purchase order issued to supplier.",
            ),
            (
                4,
                "GOODS_RECEIPT",
                "Goods Receipt",
                "warehouse-service",
                "Dock receipt recorded and stock replenished.",
            ),
            (
                5,
                "SUPPLIER_INVOICE",
                "Supplier Invoice Receipt",
                "procurement-service",
                "Vendor invoice captured.",
            ),
            (
                6,
                "THREE_WAY_MATCH",
                "Three-Way Matching",
                "finance-service",
                "PO, goods receipt, and invoice matched.",
            ),
            (
                7,
                "ACCOUNTS_PAYABLE",
                "Accounts Payable",
                "finance-service",
                "Approved payable liability recorded.",
            ),
            (
                8,
                "SUPPLIER_PAYMENT",
                "Supplier Payment",
                "payment-service",
                "Idempotent AP settlement executed.",
            ),
            (
                9,
                "LEDGER_POSTING",
                "Ledger Posting",
                "finance-service",
                "Balanced AP settlement journal posted.",
            ),
        ],
    },
    {
        "code": "RECORD_TO_REPORT",
        "name": "Record-to-Report",
        "template_type": "R2R",
        "bu_code": "FINANCE",
        "team_code": "finance-sys",
        "description": (
            "Transaction journal capture, balanced ledger posting, account reconciliation, "
            "period-end close validation, and financial reporting."
        ),
        "is_live": True,
        "sla_target_seconds": 600,
        "stages": [
            (
                1,
                "JOURNAL_CAPTURE",
                "Journal Capture",
                "finance-service",
                "Sub-ledger entries queued for posting.",
            ),
            (
                2,
                "LEDGER_POSTING",
                "Ledger Posting",
                "finance-service",
                "Balanced double-entry lines posted.",
            ),
            (
                3,
                "ACCOUNT_RECONCILIATION",
                "Account Reconciliation",
                "job-scheduler",
                "Control balances reconciled.",
            ),
            (
                4,
                "PERIOD_CLOSE",
                "Period-End Close",
                "finance-service",
                "Period close checks verified (zero unposted entries).",
            ),
            (
                5,
                "FINANCIAL_REPORTING",
                "Financial Reporting",
                "analytics-service",
                "Trial balance & period summary generated.",
            ),
        ],
    },
    {
        "code": "PLAN_TO_PRODUCE",
        "name": "Plan-to-Produce",
        "template_type": "M2P",
        "bu_code": "MANUFACTURING",
        "team_code": "manufacturing-eng",
        "description": (
            "Demand planning, production scheduling, material availability, BOM validation, "
            "raw-material reservation, batch execution, finished-goods receipt, and costing."
        ),
        "is_live": True,
        "sla_target_seconds": 900,
        "stages": [
            (
                1,
                "DEMAND_PLAN",
                "Demand Planning",
                "manufacturing-service",
                "Demand forecast translated to target SKU quantity.",
            ),
            (
                2,
                "PRODUCTION_PLAN",
                "Production Planning",
                "manufacturing-service",
                "Production order scheduled at plant.",
            ),
            (
                3,
                "MATERIAL_AVAILABILITY",
                "Material Availability",
                "inventory-service",
                "Component stock verified.",
            ),
            (
                4,
                "BOM_VALIDATION",
                "BOM Validation",
                "manufacturing-service",
                "Bill of materials validated.",
            ),
            (
                5,
                "RAW_MATERIAL_RESERVATION",
                "Raw-Material Reservation",
                "inventory-service",
                "Atomic raw-material hold applied.",
            ),
            (
                6,
                "PRODUCTION_EXECUTION",
                "Production Execution",
                "manufacturing-service",
                "Manufacturing batch executed.",
            ),
            (
                7,
                "FINISHED_GOODS_RECEIPT",
                "Finished-Goods Receipt",
                "manufacturing-service",
                "Good units recorded and inspected.",
            ),
            (
                8,
                "INVENTORY_UPDATE",
                "Inventory Update",
                "inventory-service",
                "Finished-goods stock incremented.",
            ),
            (
                9,
                "PRODUCTION_COSTING",
                "Production Costing",
                "finance-service",
                "WIP-to-Inventory costing journal posted.",
            ),
        ],
    },
]


def seed_northstar(db: Session) -> Organization:
    """Idempotently seed Northstar Industrial Group, CMDB topology, and process templates."""
    org = db.scalar(select(Organization).where(Organization.slug == NORTHSTAR_SLUG))
    created_org = False
    if org is None:
        org = Organization(
            slug=NORTHSTAR_SLUG,
            name="Northstar Industrial Group",
            industry="Manufacturing, Distribution & Digital Commerce",
            description=(
                "Synthetic multinational enterprise environment powering PulseTrace "
                "observability, CMDB impact mapping, and incident investigation workflows."
            ),
        )
        db.add(org)
        db.flush()
        created_org = True

    bu_map: dict[str, BusinessUnit] = {}
    for code, name, region, desc in BUSINESS_UNITS:
        bu = db.scalar(
            select(BusinessUnit).where(
                BusinessUnit.organization_id == org.id, BusinessUnit.code == code
            )
        )
        if bu is None:
            bu = BusinessUnit(
                organization_id=org.id, code=code, name=name, region=region, description=desc
            )
            db.add(bu)
            db.flush()
        bu_map[code] = bu

    team_map: dict[str, Team] = {}
    for code, name, bu_code, email in TEAMS:
        team = db.scalar(select(Team).where(Team.organization_id == org.id, Team.code == code))
        if team is None:
            team = Team(
                organization_id=org.id,
                business_unit_id=bu_map[bu_code].id,
                code=code,
                name=name,
                on_call_email_synthetic=email,
            )
            db.add(team)
            db.flush()
        team_map[code] = team

    for email, display_name, role, team_code in USERS:
        existing_user = db.scalar(select(User).where(User.email_synthetic == email))
        if existing_user is None:
            db.add(
                User(
                    organization_id=org.id,
                    team_id=team_map[team_code].id,
                    email_synthetic=email,
                    display_name=display_name,
                    role=role,
                    is_active=True,
                )
            )

    ci_map: dict[str, ConfigItem] = {}
    for (
        ci_key,
        name,
        ci_type,
        layer,
        criticality,
        team_code,
        bu_code,
        endpoint,
        meta,
    ) in CONFIG_ITEMS:
        ci = db.scalar(
            select(ConfigItem).where(
                ConfigItem.organization_id == org.id, ConfigItem.ci_key == ci_key
            )
        )
        if ci is None:
            ci = ConfigItem(
                organization_id=org.id,
                ci_key=ci_key,
                name=name,
                ci_type=ci_type,
                layer=layer,
                criticality=criticality,
                environment="local-sandbox",
                status="operational",
                owner_team_id=team_map[team_code].id,
                business_unit_id=bu_map[bu_code].id,
                endpoint_url=endpoint,
                metadata_json=meta,
            )
            db.add(ci)
            db.flush()
        ci_map[ci_key] = ci

    for src_key, dst_key, rel_type, crit in RELATIONSHIPS:
        src = ci_map[src_key]
        dst = ci_map[dst_key]
        exists = db.scalar(
            select(CIRelationship).where(
                CIRelationship.organization_id == org.id,
                CIRelationship.source_ci_id == src.id,
                CIRelationship.target_ci_id == dst.id,
                CIRelationship.relationship_type == rel_type,
            )
        )
        if exists is None:
            db.add(
                CIRelationship(
                    organization_id=org.id,
                    source_ci_id=src.id,
                    target_ci_id=dst.id,
                    relationship_type=rel_type,
                    criticality=crit,
                    metadata_json={},
                )
            )

    for pdef in PROCESS_DEFINITIONS:
        proc = db.scalar(
            select(BusinessProcess).where(
                BusinessProcess.organization_id == org.id,
                BusinessProcess.code == pdef["code"],
            )
        )
        if proc is None:
            proc = BusinessProcess(
                organization_id=org.id,
                business_unit_id=bu_map[pdef["bu_code"]].id,
                owner_team_id=team_map[pdef["team_code"]].id,
                code=pdef["code"],
                name=pdef["name"],
                template_type=pdef["template_type"],
                description=pdef["description"],
                is_live=pdef["is_live"],
                sla_target_seconds=pdef["sla_target_seconds"],
            )
            db.add(proc)
            db.flush()
        else:
            proc.is_live = pdef["is_live"]
            proc.description = pdef["description"]
            proc.owner_team_id = team_map[pdef["team_code"]].id

        desired_codes = {s[1] for s in pdef["stages"]}
        existing_stages = db.scalars(
            select(ProcessStage).where(ProcessStage.process_id == proc.id)
        ).all()
        for stale in existing_stages:
            if stale.stage_code not in desired_codes:
                db.delete(stale)
        db.flush()

        for order, stage_code, stage_name, ci_key, desc in pdef["stages"]:
            stage = db.scalar(
                select(ProcessStage).where(
                    ProcessStage.process_id == proc.id,
                    ProcessStage.stage_code == stage_code,
                )
            )
            ci_id = ci_map[ci_key].id if ci_key else None
            if stage is None:
                db.add(
                    ProcessStage(
                        process_id=proc.id,
                        stage_order=order,
                        stage_code=stage_code,
                        name=stage_name,
                        responsible_ci_id=ci_id,
                        description=desc,
                    )
                )
            else:
                stage.stage_order = order
                stage.name = stage_name
                stage.responsible_ci_id = ci_id
                stage.description = desc

    seed_governance_baseline(db, org)

    if created_org:
        db.add(
            AuditEvent(
                organization_id=org.id,
                actor_type="system",
                actor_id="seed_northstar",
                action="organization.seeded",
                resource_type="organization",
                resource_id=org.slug,
                details_json={
                    "business_units": len(BUSINESS_UNITS),
                    "teams": len(TEAMS),
                    "users": len(USERS),
                    "config_items": len(CONFIG_ITEMS),
                    "relationships": len(RELATIONSHIPS),
                    "processes": len(PROCESS_DEFINITIONS),
                },
            )
        )

    db.commit()
    db.refresh(org)
    return org
