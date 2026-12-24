import {
  ArrowRight,
  CheckCircle2,
  Circle,
  Compass,
  ExternalLink,
  Github,
  Globe,
  Linkedin,
  Mail,
  Sparkles,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { PageHeader, Panel } from "../components/ui";

const CREATOR_LINKS = {
  email: "aditya7tomar.2909@gmail.com",
  github: "https://github.com/Prometheus-Blaze",
  repo: "https://github.com/Prometheus-Blaze/PulseTrace",
  vercel: "https://vercel.com/prometheus-blaze",
  linkedin: "https://www.linkedin.com/in/aditya-tomar-547-spa",
};

const TOUR_STORAGE_KEY = "pt-guide-checklist-v2";

interface PageGuide {
  title: string;
  path: string;
  group: string;
  short: string;
  whenToOpen: string;
  firstThingToTry: string;
  aside?: string;
}

const ALL_PAGES: PageGuide[] = [
  {
    title: "Command Centre",
    path: "/",
    group: "Main Workspace",
    short:
      "Home base. Gives you the 5-second vibe check on the whole fake company — are orders going through, is anything on fire, which app is dragging its feet, and what did people change recently.",
    whenToOpen: "Literally every time you sign in.",
    firstThingToTry:
      "Scan the top 8 KPI cards, then look at Service Health Matrix sorted by p95 latency (slowest app floats right to the top).",
    aside:
      "Took me like three tries to stop squeezing 8 cards into one cursed skinny row. If you like how spacious it looks now, you're welcome.",
  },
  {
    title: "Simulation Lab",
    path: "/simulation-lab",
    group: "Main Workspace",
    short:
      "The sandbox where you get to break stuff on purpose and feel like a chaos engineer without getting fired. Push fake customer orders, inject a slow DB or failing payment, run anomaly detection, fix the fault, and verify recovery.",
    whenToOpen: "When the charts look boring and you want to watch PulseTrace actually catch a problem live.",
    firstThingToTry:
      "Admins: run the 4-step Guided Experiment. Guests: scroll down to the 68-scenario catalogue (47 actually run in the sandbox, 21 are honest reference-only docs).",
    aside:
      "Yes, there used to be a rogue vertical scrollbar literally sitting on top of the Execute buttons here. Don't ask. There was a power cut in my area that night haha.",
  },
  {
    title: "Observability",
    path: "/observability",
    group: "Main Workspace",
    short:
      "The magnifying glass. Real charts of speed & request volume over time, plus individual request receipts (spans), metrics, and structured logs linked together by trace_id.",
    whenToOpen: "When Command Centre says something is slow and you want hard numbers instead of vibes.",
    firstThingToTry:
      "Switch between Last 5m / 15m / 1h, filter down to payment-service, and flip across the Spans, OTLP Metrics, and OTLP Logs tabs.",
  },
  {
    title: "Live Topology",
    path: "/cmdb",
    group: "Main Workspace",
    short:
      "Basically Google Maps for apps and databases. Every box is a service, every line is a dependency. It overlays the static blueprint (CMDB) with actual live traffic calls.",
    whenToOpen: "When one app breaks and you want to see who else is about to have a terrible afternoon.",
    firstThingToTry:
      "Click payment-service and check Upstream (who calls it) vs Downstream (what it depends on).",
    aside:
      "Notice I didn't make the graph bounce around like a physics screensaver. It actually lets you click a box without chasing it across the screen.",
  },
  {
    title: "Business Processes",
    path: "/processes",
    group: "Main Workspace",
    short:
      "Where PulseTrace stops sounding like a server nerd and starts talking like the actual business. Holds 4 workflows: Order-to-Cash (getting paid), Procure-to-Pay (buying raw material), Record-to-Report (closing the books), and Plan-to-Produce (factory runs).",
    whenToOpen: "When you want to trace one exact order, invoice, purchase order, or shipment from start to finish.",
    firstThingToTry:
      "Click any ORD-... transaction row to open its full stage-by-stage timeline and linked OpenTelemetry spans.",
  },
  {
    title: "Incidents & Alerts",
    path: "/incidents",
    group: "Fixing Things",
    short:
      "Groups noisy duplicate warnings into one clean Incident card (so 400 screaming alerts don't wake up your phone), walks through a 9-step lifecycle from New to Closed, and runs explainable Root-Cause Analysis.",
    whenToOpen: "Whenever a red or orange card pops up on Command Centre.",
    firstThingToTry:
      "Open an incident and read Explainable Root-Cause Analysis — notice it separates 'Directly Observed Facts' from 'Suspected Causes' instead of blindly hallucinating.",
    aside:
      "The detector isn't allowed to peek at which fault was injected. If it gets it right, it actually earned it.",
  },
  {
    title: "Problem Records",
    path: "/problems",
    group: "Fixing Things",
    short:
      "Difference between Incident and Problem: Incident = 'the kitchen is on fire right now.' Problem = 'why does the toaster keep catching fire every Tuesday?' Tracks known errors (KE-...), workarounds, and permanent fixes.",
    whenToOpen: "When the same service keeps breaking repeatedly.",
    firstThingToTry:
      "Check how recurring incidents link back under one underlying Problem record.",
  },
  {
    title: "Change Management",
    path: "/changes",
    group: "Fixing Things",
    short:
      "Tracks code deploys, config tweaks, and database migrations — with approval gates before rollout and rollback buttons if things go sideways. Crucial because half of all outages happen 4 minutes after someone says 'tiny push, won't break anything.'",
    whenToOpen: "First thing after any sudden outage starts.",
    firstThingToTry:
      "Check the deployed timestamps here and compare them against the start time of an open incident.",
  },
  {
    title: "Runbooks & SOPs",
    path: "/runbooks",
    group: "Fixing Things",
    short:
      "Step-by-step fix playbooks so nobody panics and accidentally drops a production table at 3am. Only predefined, allowlisted actions can execute — raw shell/SQL injection is flat-out blocked.",
    whenToOpen: "When you have an open incident and want the approved checklist to handle it.",
    firstThingToTry:
      "Look at the risk level and approval gate on a runbook before it executes.",
  },
  {
    title: "PulseQL AI",
    path: "/pulseql",
    group: "Ask & Measure",
    short:
      "A safe, locked-down query language (PulseQL) plus an AI helper box. Converts a normal question into a validated AST, compiles read-only parameterized SQL, and blocks sensitive tables (users, sessions, ground truth, audit logs).",
    whenToOpen: "When you want quick answers across services, incidents, alerts, or transactions without clicking 5 screens.",
    firstThingToTry:
      "Hit Preset #1 and click Compile & Execute PulseQL. Check the badge: it honestly tells you if a live LLM key is hooked up or if it's running in deterministic rule mode.",
    aside:
      "No fake 'AI typing...' animations here. If there's no API key, it straight up tells you it's using deterministic rules.",
  },
  {
    title: "Analytics & SLOs",
    path: "/analytics",
    group: "Ask & Measure",
    short:
      "The report card. Tracks MTTD (how fast we spot trouble), MTTA (how fast someone picks up), MTTR (how fast it's fixed), SLO/SLA error budgets, CSV export, and the Benchmark v1/v2/v3 suite.",
    whenToOpen: "When you want hard scores, error budgets, or to grade the detector's accuracy with confusion matrices and 95% Wilson confidence intervals.",
    firstThingToTry:
      "Flip between Executive View and Engineering View, then peek at the Benchmark v3 dropdown (includes an 8-tier RCA ablation where we literally delete half the dependency map to see if it still works).",
  },
  {
    title: "Platform Health",
    path: "/platform-health",
    group: "Under the Hood",
    short:
      "Who monitors the monitoring app? Shows PulseTrace's own API speed, database ping, Redis status, retention policies, and keeps its own stats strictly isolated so a slow dashboard click never fakes a Northstar outage.",
    whenToOpen: "When you want to verify Neon Postgres and Upstash Redis are both actually green right now.",
    firstThingToTry:
      "Check the Three-Domain Telemetry Isolation table: pulsetrace_internal says NO · ISOLATED.",
  },
  {
    title: "Jobs & Automation",
    path: "/jobs",
    group: "Under the Hood",
    short:
      "History of scheduled background tasks and batch sweeps — order reconciliations, inventory reorder checks, period-end sweeps, and serverless burst runs.",
    whenToOpen: "When totals look slightly behind or a job shows PARTIAL / FAILED.",
    firstThingToTry:
      "Inspect the latest O2C_RECONCILIATION_BURST row and hover its summary column.",
  },
  {
    title: "Integrations",
    path: "/integrations",
    group: "Under the Hood",
    short:
      "Tracks messages traveling between services (like 'order.completed') using a transactional outbox so events don't vanish into thin air if the receiver blips. Failed ones land in DLQ (dead-letter queue) instead of dying silently.",
    whenToOpen: "When one app says 'I finished my part!' and the next app says 'never heard of it.'",
    firstThingToTry:
      "Sort by status to spot DELIVERED vs DLQ records.",
  },
  {
    title: "Audit Log",
    path: "/audit",
    group: "Under the Hood",
    short:
      "The receipts. Every login, fault, incident transition, approval, and PulseQL run is logged and chained via SHA-256 hashes (each row fingerprints the row before it). Tamper with one row and the chain verifier immediately calls it out.",
    whenToOpen: "When you want proof of who did what, or want to verify the cryptographic chain live.",
    firstThingToTry:
      "Click Verify Chain Integrity (admins/auditors) or Export NDJSON to download a hash-verified copy.",
  },
  {
    title: "Users & RBAC",
    path: "/users",
    group: "Under the Hood",
    short:
      "Admin-only account manager across 11 enterprise roles (from Executive Read-Only up to Enterprise Administrator), session token rotation, and password changes (scrypt salted hashing, 10+ chars enforced).",
    whenToOpen: "Only visible to Admins — if you're in Guest mode you won't even see it in the sidebar (and the backend enforces 403 even if you hit the URL directly).",
    firstThingToTry:
      "Change password or rotate your session token to see old cookies invalidated on the spot.",
    aside:
      "Added eye toggles on every password field after staring at 29 black dots for 5 minutes wondering if I forgot a letter.",
  },
  {
    title: "Env & Roadmap",
    path: "/roadmap",
    group: "Under the Hood",
    short:
      "Honest checklist of what's running live here vs what belongs in local Docker or optional paid tools (Grafana Tempo, Loki, Prometheus, live OpenAI key, k6/Locust).",
    whenToOpen: "When you want zero BS on what's actually deployed vs deferred.",
    firstThingToTry:
      "Compare the Vercel $0 Hobby setup against the local 13-container Compose setup.",
  },
];

const BUSINESS_FLOWS = [
  {
    code: "ORDER_TO_CASH",
    name: "Order-to-Cash (O2C)",
    vibe: "Someone buys something → we get paid → we ship it → accounting balances.",
    steps:
      "Customer Order → Order Validation → Inventory Reservation → Payment Auth & Capture → Warehouse Fulfilment → Shipment → Invoice → Accounting Reconciliation.",
  },
  {
    code: "PROCURE_TO_PAY",
    name: "Procure-to-Pay (P2P)",
    vibe: "We need raw parts → buy from supplier → make sure what arrived matches the bill → pay them.",
    steps:
      "Requisition → Approval → Supplier PO → Goods Receipt → Vendor Invoice → 3-Way Match → Accounts Payable → Settlement → Ledger Posting.",
  },
  {
    code: "RECORD_TO_REPORT",
    name: "Record-to-Report (R2R)",
    vibe: "Make sure every dollar in = dollar out at the end of the month so finance doesn't cry.",
    steps:
      "Business Events → Journal Generation → Balanced Debit/Credit Ledger Posting → Reconciliation → Period-End Close → Reporting.",
  },
  {
    code: "PLAN_TO_PRODUCE",
    name: "Plan-to-Produce (P2P / M2P)",
    vibe: "Check if we actually have enough screws & motors → build the batch → stock the finished item.",
    steps:
      "Demand Plan → Production Order → Bill-of-Materials Check → Raw Material Reservation → Manufacturing Batch → Finished-Goods Receipt → Costing.",
  },
];

const THIRTEEN_SERVICES = [
  ["api-gateway", "Front door receiving customer orders and routing calls."],
  ["order-service", "Validates orders and keeps order lifecycle state."],
  ["inventory-service", "Atomic stock reservations (no overselling when 2 people click Buy together)."],
  ["payment-service", "Idempotent auth/capture/refund (clicking twice never charges twice)."],
  ["warehouse-service", "Picking, packing, and shipment creation."],
  ["finance-service", "Invoices, balanced double-entry journals, and reconciliation."],
  ["customer-portal", "Customer-facing order intake entry layer."],
  ["procurement-service", "Supplier purchase orders, requisitions, and 3-way matching."],
  ["integration-gateway", "Transactional outbox, retries, dead-letter queue & replay."],
  ["notification-service", "Event-driven customer/internal alerts."],
  ["job-scheduler", "Recurring sweeps, batch syncs, and runtime baseline tracking."],
  ["analytics-service", "Reporting & ETL aggregation jobs."],
  ["manufacturing-service", "BOM checks, raw material holds, and factory batch runs."],
];

const GLOSSARY: Array<{ term: string; plain: string }> = [
  {
    term: "p50 / p95 / p99 latency",
    plain:
      "Normal averages lie. If 9 people wait 10ms and 1 person waits 9 seconds, the average looks 'meh' even though someone is furious. p50 = middle user. p95 = 95% of users were faster than this. p99 = worst 1%.",
  },
  {
    term: "Span & Trace",
    plain:
      "Imagine ordering biryani. The whole trip (app → restaurant → rider → your door) is a Trace. Each individual leg (restaurant cooking = 18 mins, rider stuck in traffic = 12 mins) is a Span.",
  },
  {
    term: "CMDB / Topology",
    plain:
      "Corporate word for a map of all apps, databases, queues, and which ones need each other to survive.",
  },
  {
    term: "SLO / SLA / Error Budget",
    plain:
      "SLO = team promise ('99.5% of payments succeed'). SLA = customer contract promise. Error budget = the tiny slice of allowed failure (0.5%) before alarms start going off.",
  },
  {
    term: "Outbox & DLQ",
    plain:
      "Outbox = write the message to your own DB first so it doesn't disappear if Wi-Fi blinks mid-send. DLQ = parking lot for messages that kept failing so humans can inspect & replay them later.",
  },
  {
    term: "Incident vs Problem",
    plain:
      "Incident = 'app is slow right now, stop the bleeding.' Problem = 'this is the 4th outage this month, fix the actual bug.'",
  },
  {
    term: "RCA (Root-Cause Analysis)",
    plain:
      "Finding who started the domino chain. If api-gateway is slow only because payment-service's DB froze, the root cause is payment-service — not api-gateway.",
  },
  {
    term: "Ground-Truth Isolation",
    plain:
      "The detector and RCA engine literally cannot read the FaultInjection table while diagnosing. Only AFTER they write down their guess does the evaluator peek at the real answer to score them.",
  },
  {
    term: "RBAC (11 roles)",
    plain:
      "Backend-enforced permissions. Guest can look at charts; Admin can inject faults or add users. Hiding buttons is just polite UX — the API itself returns 403.",
  },
  {
    term: "PulseQL",
    plain:
      "A tiny read-only query language I wrote so users or AI can pull structured answers without ever allowing raw DROP TABLE SQL.",
  },
  {
    term: "SHA-256 Audit Chain",
    plain:
      "Each audit row hashes its own content + the previous row's hash. Secretly alter row #3 in Postgres and rows #3..#99 instantly fail verification.",
  },
  {
    term: "Idempotency & Saga Compensation",
    plain:
      "Idempotency = retrying the same request doesn't charge or reserve stock twice. Compensation = if step 4 (warehouse) fails, step 3 (payment) refunds and step 2 (stock) releases automatically.",
  },
  {
    term: "Ablation Study (Benchmark v3)",
    plain:
      "We turn off pieces of the RCA engine one by one (e.g., hide the dependency graph, or delete half the CMDB edges) and measure how much accuracy drops. Proves each signal actually pulls its weight.",
  },
  {
    term: "Serverless Demo Mode",
    plain:
      "Vercel Hobby ($0/mo) can't keep 13 separate Docker containers running 24/7. So the live website executes bounded 8-order bursts directly into real Neon Postgres while honoring active fault rows. Full 13-container HTTP mesh runs locally or via Docker.",
  },
];

const CHECKLIST_STEPS = [
  "Skim 'What even is PulseTrace?' so the whole concept clicks in 30 seconds.",
  "Open Command Centre and spot which service has the highest p95 latency.",
  "Click into Business Processes and trace one ORD-... order from start to finish.",
  "Open Live Topology and click payment-service to see what depends on it.",
  "Visit Observability and compare p50 vs p95 latency across the services table.",
  "Open Incidents & Alerts, pick an incident, and read the Root-Cause Analysis card.",
  "Browse Simulation Lab's 68-scenario catalogue (try filtering by compound or database).",
  "Open PulseQL AI, click Preset #1, and run a safe read-only query.",
  "Visit Platform Health and confirm PostgreSQL + Redis are both green.",
  "Open Audit Log and check the SHA-256 hash chain entries.",
];

export function GuidePage() {
  const [checked, setChecked] = useState<boolean[]>(() => {
    if (typeof window === "undefined") return CHECKLIST_STEPS.map(() => false);
    try {
      const saved = JSON.parse(window.localStorage.getItem(TOUR_STORAGE_KEY) ?? "null");
      if (Array.isArray(saved) && saved.length === CHECKLIST_STEPS.length) return saved;
    } catch {
      // ignore
    }
    return CHECKLIST_STEPS.map(() => false);
  });
  const [badgeTaps, setBadgeTaps] = useState(0);
  const [secretNoteOpen, setSecretNoteOpen] = useState(false);

  useEffect(() => {
    window.localStorage.setItem(TOUR_STORAGE_KEY, JSON.stringify(checked));
  }, [checked]);

  const toggleStep = (idx: number) => {
    setChecked((prev) => prev.map((v, i) => (i === idx ? !v : v)));
  };

  const doneCount = checked.filter(Boolean).length;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Start Here — The Complete No-Jargon Guide"
        subtitle="Read this once and you'll know your way around the whole site better than someone squinting at an SAP portal for the first time."
        actions={
          <button
            type="button"
            onClick={() => setBadgeTaps((c) => c + 1)}
            className="pt-btn pt-btn-secondary font-mono text-[12px]"
            title="Just my name. Definitely nothing weird happens if you click it a few times."
          >
            <Sparkles size={14} aria-hidden="true" />
            by admin Aditya Tomar
          </button>
        }
      />

      {badgeTaps >= 5 ? (
        <div
          role="status"
          className="rounded-md border p-4 text-[13.5px]"
          style={{
            backgroundColor: "var(--pt-ok-bg)",
            borderColor: "var(--pt-ok-border)",
            color: "var(--pt-text)",
          }}
        >
          <strong className="font-mono" style={{ color: "var(--pt-ok)" }}>
            // alright you found the tap easter egg ({badgeTaps} taps)
          </strong>
          <p className="mt-1">
            Congrats, you have the exact curiosity of a good engineer (or you're procrastinating
            something important — either way I respect it). Fun fact: the entire backend, Postgres
            16, Redis, and frontend run live for literally <strong>$0/month</strong>.
          </p>
        </div>
      ) : null}

      <div className="flex flex-wrap gap-2 text-[12.5px]">
        {[
          ["#what-is-this", "What is this?"],
          ["#architecture", "How it works"],
          ["#northstar", "Northstar & 13 Services"],
          ["#checklist", `10-Step Tour (${doneCount}/${CHECKLIST_STEPS.length})`],
          ["#every-page", "Every Page (17)"],
          ["#security-ai", "Security, AI & Benchmarks"],
          ["#glossary", "Jargon Translator"],
          ["#run-locally", "Run It Yourself"],
          ["#about-creator", "About Aditya"],
        ].map(([href, label]) => (
          <a
            key={href}
            href={href}
            className="rounded border px-3 py-1.5 font-medium transition-opacity hover:opacity-80"
            style={{
              backgroundColor: "var(--pt-surface)",
              borderColor: "var(--pt-border)",
              color: "var(--pt-accent)",
            }}
          >
            {label}
          </a>
        ))}
      </div>

      <section id="what-is-this" className="scroll-mt-6">
        <Panel
          title="First things first — what even is PulseTrace?"
          subtitle="No buzzwords. Just the actual point of the project."
        >
          <div className="space-y-3 text-[14px] leading-relaxed" style={{ color: "var(--pt-text-secondary)" }}>
            <p>
              Normal monitoring apps are weirdly unhelpful during a real outage. A database stalls
              and the dashboard screams <span className="font-mono font-semibold">LATENCY SPIKE!</span>{" "}
              Cool, nice red chart, zero clue what actually broke for customers.
            </p>
            <p>
              <strong>PulseTrace connects tech failures to actual business consequences.</strong>{" "}
              When the payment database gets 650ms slower, PulseTrace doesn't just shrug and draw a
              red line. It traces the domino effect through orders, inventory, warehouse shipments,
              and accounting — then tells you:
            </p>
            <ul className="list-disc space-y-1 pl-6">
              <li>What actually started the mess (not just the innocent app stuck waiting on it).</li>
              <li>Which business process got hit and which exact order IDs got slowed or failed.</li>
              <li>Hard observed facts vs guesses — separated cleanly so nobody jumps to conclusions.</li>
              <li>Whether a recent code change happened right before the spike (as a clue, not proof).</li>
              <li>Which team owns it, which safe runbook applies, and whether it actually recovered.</li>
            </ul>
            <p className="text-[13px]" style={{ color: "var(--pt-text-muted)" }}>
              Side note: the whole vibe is inspired by tools like Datadog, ServiceNow, and SAP —
              except without needing a 400-page vendor manual or a Fortune 500 budget just to run it.
            </p>
          </div>
        </Panel>
      </section>

      <section id="architecture" className="scroll-mt-6">
        <Panel
          title="How the whole platform fits together (the big picture)"
          subtitle="Same codebase, two ways to run it — and honestly how this live $0/mo site works."
        >
          <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-4 text-[13.5px]">
            <div className="pt-subcard p-3.5">
              <div className="font-mono text-[12px] font-bold" style={{ color: "var(--pt-accent)" }}>
                1. FRONTEND (VERCEL)
              </div>
              <p className="mt-1.5 leading-relaxed" style={{ color: "var(--pt-text-secondary)" }}>
                React 19 + TypeScript + Vite + Tailwind CSS. Talks to <code>/api/*</code> on the
                exact same domain so cookies work cleanly with zero weird cross-origin glitches.
              </p>
            </div>
            <div className="pt-subcard p-3.5">
              <div className="font-mono text-[12px] font-bold" style={{ color: "var(--pt-accent)" }}>
                2. BACKEND (FASTAPI)
              </div>
              <p className="mt-1.5 leading-relaxed" style={{ color: "var(--pt-text-secondary)" }}>
                Runs via Vercel Services (Beta) in Python 3.13. Handles auth, RBAC, CMDB, processes,
                anomaly detection, RCA, PulseQL compiler, SLOs, audit chain, and OTLP receivers.
              </p>
            </div>
            <div className="pt-subcard p-3.5">
              <div className="font-mono text-[12px] font-bold" style={{ color: "var(--pt-ok)" }}>
                3. DATA (NEON + UPSTASH)
              </div>
              <p className="mt-1.5 leading-relaxed" style={{ color: "var(--pt-text-secondary)" }}>
                Real managed PostgreSQL 16 (Neon free tier, Alembic <code>0001..0005</code>) +
                real managed Redis (Upstash free tier, sliding-window rate limiter).
              </p>
            </div>
            <div className="pt-subcard p-3.5">
              <div className="font-mono text-[12px] font-bold" style={{ color: "var(--pt-warn)" }}>
                4. HOSTED vs FULL LOCAL
              </div>
              <p className="mt-1.5 leading-relaxed" style={{ color: "var(--pt-text-secondary)" }}>
                On Vercel's $0 plan, bursts write realistic orders &amp; spans straight to Postgres
                honoring active faults. Locally (or via Docker Compose), all 13 separate FastAPI
                microservices talk over real HTTP with W3C trace headers.
              </p>
            </div>
          </div>

          <details className="pt-subcard mt-3 p-3 text-[13px]">
            <summary className="cursor-pointer font-semibold">
              Psst — why did PostgreSQL 16 throw a fit the first time CI ran?
            </summary>
            <p className="mt-1.5" style={{ color: "var(--pt-text-muted)" }}>
              Local SQLite didn't care how long a string column was. The second real PostgreSQL 16
              spun up on GitHub Actions, it yelled because Alembic's default{" "}
              <code>version_num</code> column is 32 chars and one of my migration names was 33 chars
              long. Literally one character. Widened it to 128 and everything went green.
            </p>
          </details>
        </Panel>
      </section>

      <section id="northstar" className="scroll-mt-6">
        <Panel
          title="Meet Northstar Industrial Group (our fake company)"
          subtitle="100% synthetic data. No real people, no real credit cards, no real factory."
        >
          <div className="space-y-4">
            <div className="grid gap-3 md:grid-cols-2">
              {BUSINESS_FLOWS.map((bf) => (
                <div key={bf.code} className="pt-subcard p-3.5 text-[13.5px]">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-bold">{bf.name}</span>
                    <span className="font-mono text-[11px]" style={{ color: "var(--pt-accent)" }}>
                      {bf.code}
                    </span>
                  </div>
                  <p className="mt-1 font-medium" style={{ color: "var(--pt-text-secondary)" }}>
                    {bf.vibe}
                  </p>
                  <p className="mt-1.5 font-mono text-[11.5px]" style={{ color: "var(--pt-text-muted)" }}>
                    {bf.steps}
                  </p>
                </div>
              ))}
            </div>

            <div>
              <div className="mb-2 text-[13.5px] font-bold">
                The 13 microservices behind Northstar (each with its own data boundary)
              </div>
              <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3 text-[12.5px]">
                {THIRTEEN_SERVICES.map(([name, desc]) => (
                  <div key={name} className="pt-subcard p-2.5">
                    <div className="font-mono font-bold" style={{ color: "var(--pt-text)" }}>
                      {name}
                    </div>
                    <div className="mt-0.5" style={{ color: "var(--pt-text-muted)" }}>
                      {desc}
                    </div>
                  </div>
                ))}
              </div>
              <p className="mt-2 text-[12.5px]" style={{ color: "var(--pt-text-muted)" }}>
                That one week where I got stubborn about "no giant shared database where every
                service cheats and joins every table" definitely cost me extra sleep — worth it
                though.
              </p>
            </div>
          </div>
        </Panel>
      </section>

      <section id="checklist" className="scroll-mt-6">
        <Panel
          title={`10-Step Interactive Tour (${doneCount}/${CHECKLIST_STEPS.length} done)`}
          subtitle="Check these off as you click around. Saves in your browser automatically."
          actions={
            doneCount > 0 ? (
              <button
                type="button"
                onClick={() => setChecked(CHECKLIST_STEPS.map(() => false))}
                className="pt-btn pt-btn-secondary pt-btn-sm"
              >
                Reset
              </button>
            ) : undefined
          }
        >
          <div className="space-y-2">
            {CHECKLIST_STEPS.map((step, idx) => {
              const done = checked[idx];
              return (
                <button
                  key={step}
                  type="button"
                  onClick={() => toggleStep(idx)}
                  className="flex w-full cursor-pointer items-start gap-3 rounded border px-3.5 py-2.5 text-left text-[13.5px] transition-colors"
                  style={{
                    backgroundColor: done ? "var(--pt-ok-bg)" : "var(--pt-surface-muted)",
                    borderColor: done ? "var(--pt-ok-border)" : "var(--pt-border)",
                    color: done ? "var(--pt-ok)" : "var(--pt-text)",
                  }}
                >
                  {done ? (
                    <CheckCircle2 size={18} className="mt-0.5 shrink-0" aria-hidden="true" />
                  ) : (
                    <Circle size={18} className="mt-0.5 shrink-0" aria-hidden="true" />
                  )}
                  <span className={done ? "line-through opacity-85" : ""}>
                    <strong>Step {idx + 1}:</strong> {step}
                  </span>
                </button>
              );
            })}
          </div>
          {doneCount === CHECKLIST_STEPS.length ? (
            <div
              className="mt-3 rounded border p-3 text-[13.5px] font-medium"
              style={{
                backgroundColor: "var(--pt-ok-bg)",
                borderColor: "var(--pt-ok-border)",
                color: "var(--pt-ok)",
              }}
            >
              10/10 done! You officially know this app better than half the people who stare at
              real enterprise portals all day.
            </div>
          ) : null}
        </Panel>
      </section>

      <section id="every-page" className="scroll-mt-6">
        <Panel
          title={`Every Single Page Explained (${ALL_PAGES.length} pages)`}
          subtitle="What it does, when you'd open it, what to try first, and the occasional honest dev aside."
        >
          <div className="grid gap-3 lg:grid-cols-2">
            {ALL_PAGES.map((pg) => (
              <div key={pg.path} className="pt-subcard flex flex-col justify-between p-4">
                <div>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-[15px] font-semibold">{pg.title}</span>
                    <span
                      className="rounded px-2 py-0.5 font-mono text-[11px] font-semibold uppercase"
                      style={{
                        backgroundColor: "var(--pt-accent-soft)",
                        color: "var(--pt-accent)",
                      }}
                    >
                      {pg.group}
                    </span>
                  </div>
                  <p className="mt-2 text-[13.5px] leading-relaxed" style={{ color: "var(--pt-text-secondary)" }}>
                    {pg.short}
                  </p>
                  <p className="mt-2 text-[12.5px]" style={{ color: "var(--pt-text-muted)" }}>
                    <strong>When to open:</strong> {pg.whenToOpen}
                  </p>
                  <p className="mt-1 text-[12.5px]" style={{ color: "var(--pt-text-muted)" }}>
                    <strong>Try first:</strong> {pg.firstThingToTry}
                  </p>
                  {pg.aside ? (
                    <p
                      className="mt-2 rounded border border-dashed px-2.5 py-1.5 text-[12px] italic"
                      style={{ borderColor: "var(--pt-border)", color: "var(--pt-text-muted)" }}
                    >
                      {pg.aside}
                    </p>
                  ) : null}
                </div>
                <div className="mt-3 border-t pt-2" style={{ borderColor: "var(--pt-border)" }}>
                  <Link
                    to={pg.path}
                    className="inline-flex items-center gap-1.5 text-[13px] font-semibold hover:underline"
                    style={{ color: "var(--pt-accent)" }}
                  >
                    Open {pg.title} <ArrowRight size={14} aria-hidden="true" />
                  </Link>
                </div>
              </div>
            ))}
          </div>
        </Panel>
      </section>

      <section id="security-ai" className="scroll-mt-6">
        <Panel
          title="The Nerdy Stuff Made Simple: Security, AI & Benchmarks"
          subtitle="Stuff recruiters & engineers usually ask about first — explained without sounding like a textbook."
        >
          <div className="grid gap-3 md:grid-cols-3 text-[13.5px]">
            <div className="pt-subcard p-3.5">
              <div className="font-bold" style={{ color: "var(--pt-ok)" }}>
                Security That Isn't Fake
              </div>
              <ul className="mt-2 list-disc space-y-1 pl-4" style={{ color: "var(--pt-text-secondary)" }}>
                <li>Passwords hashed with scrypt + random salt (never plain text).</li>
                <li>Browser logins live in <code>HttpOnly</code> + <code>Secure</code> cookies — JS can't steal them.</li>
                <li>Every mutation requires a matching <code>X-CSRF-Token</code> + allowed Origin.</li>
                <li>SSE streams use cookies instead of leaking tokens inside URLs.</li>
                <li>Every audit row is SHA-256 hash-chained &amp; exportable as NDJSON.</li>
              </ul>
            </div>
            <div className="pt-subcard p-3.5">
              <div className="font-bold" style={{ color: "var(--pt-accent)" }}>
                PulseQL &amp; Honest AI
              </div>
              <ul className="mt-2 list-disc space-y-1 pl-4" style={{ color: "var(--pt-text-secondary)" }}>
                <li>Closed allowlist DSL (depth ≤ 5, max 500 rows, parameterized SQL).</li>
                <li>Sensitive tables (users, sessions, ground truth) are flat-out blocked.</li>
                <li>AI proposals never run automatically — a human approves first.</li>
                <li>No OpenAI key set? It honestly runs deterministic rules (no pretend AI).</li>
                <li>Prompt-injection attempts can't escape the compiler allowlist.</li>
              </ul>
            </div>
            <div className="pt-subcard p-3.5">
              <div className="font-bold" style={{ color: "var(--pt-warn)" }}>
                How PulseTrace Grades Itself
              </div>
              <ul className="mt-2 list-disc space-y-1 pl-4" style={{ color: "var(--pt-text-secondary)" }}>
                <li>68 scenarios total: 47 actually executable (incl. 10 compound multi-faults).</li>
                <li>Benchmark v3 splits parameter shifts vs completely withheld scenario families.</li>
                <li>8-tier RCA ablation tests deleting CMDB edges, traces, or change signals.</li>
                <li>Reports confusion matrices + 95% Wilson confidence intervals.</li>
                <li>93 local tests + 4/4 GitHub Actions CI jobs (incl. real Postgres 16).</li>
              </ul>
            </div>
          </div>

          <div className="mt-3">
            <button
              type="button"
              onClick={() => setSecretNoteOpen((v) => !v)}
              className="cursor-pointer font-mono text-[12px] underline opacity-75 hover:opacity-100"
              style={{ color: "var(--pt-text-muted)" }}
            >
              {secretNoteOpen
                ? "hide the slightly embarrassing design note"
                : "don't click this if you judge fonts"}
            </button>
            {secretNoteOpen ? (
              <p className="mt-1.5 text-[13px] italic" style={{ color: "var(--pt-text-muted)" }}>
                Wait — I spent way too long picking between modern tiny sans fonts and this slightly
                old-school Georgia + IBM Plex Mono combo. Zero regrets. My eyes stopped hurting
                immediately.
              </p>
            ) : null}
          </div>
        </Panel>
      </section>

      <section id="glossary" className="scroll-mt-6">
        <Panel
          title="The No-Degree Jargon Translator"
          subtitle="Big corporate words turned into plain English."
        >
          <div className="grid gap-3 md:grid-cols-2">
            {GLOSSARY.map((g) => (
              <div key={g.term} className="pt-subcard p-3.5 text-[13.5px]">
                <div className="font-mono font-bold" style={{ color: "var(--pt-accent)" }}>
                  {g.term}
                </div>
                <p className="mt-1 leading-relaxed" style={{ color: "var(--pt-text-secondary)" }}>
                  {g.plain}
                </p>
              </div>
            ))}
          </div>
        </Panel>
      </section>

      <section id="run-locally" className="scroll-mt-6">
        <Panel
          title="Want to run the full 13-service HTTP mesh on your own laptop?"
          subtitle="Works cleanly on Windows with 8 GB RAM — no Docker required."
        >
          <div className="space-y-2.5 text-[13.5px]" style={{ color: "var(--pt-text-secondary)" }}>
            <p>
              Because this hosted version stays free ($0/mo), it uses fast Postgres burst runs. If
              you want to watch all 13 separate FastAPI processes actually talk to each other over
              real localhost ports with W3C traces, clone the repo and run:
            </p>
            <pre
              className="pt-scroll-x rounded border p-3.5 font-mono text-[12px] leading-relaxed"
              style={{ backgroundColor: "var(--pt-surface-muted)", borderColor: "var(--pt-border)" }}
            >
{`git clone https://github.com/Prometheus-Blaze/PulseTrace.git
cd PulseTrace
python -m venv .venv
.\\.venv\\Scripts\\python.exe -m pip install -e ".[dev]"
Copy-Item .env.example .env
.\\.venv\\Scripts\\python.exe scripts\\init_local.py
$env:SIMULATOR_FAULT_INJECTION_ENABLED="true"
$env:SIMULATOR_ENVIRONMENT_TAG="local-sandbox"
.\\.venv\\Scripts\\python.exe scripts\\run_local_slice.py --group o2c`}
            </pre>
            <p className="text-[12.5px]" style={{ color: "var(--pt-text-muted)" }}>
              In a second terminal: <code>cd frontend; npm install; npm run dev</code>{" "}
              (or use <code>infra/docker/docker-compose.yml</code> if you have Docker). Even works
              with the official OpenTelemetry SDK script in <code>scripts/independent_otel_app.py</code>.
            </p>
          </div>
        </Panel>
      </section>

      <section id="about-creator" className="scroll-mt-6">
        <Panel
          title="About the Creator"
          subtitle="Wanna talk software, internships, collabs, or roast my font taste? Hmu."
        >
          <div className="space-y-4 text-[14px] leading-relaxed" style={{ color: "var(--pt-text-secondary)" }}>
            <p>
              Made by <strong>Aditya Tomar</strong> (<code>Prometheus-Blaze</code>). I got tired of
              cookie-cutter to-do list portfolio projects and wanted to build something that feels
              like a real engineering platform — end-to-end, actually tested, honestly documented,
              and deployed live for literally zero rupees a month.
            </p>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              <a
                href={`mailto:${CREATOR_LINKS.email}`}
                className="pt-subcard flex items-center gap-3 p-3.5 font-medium transition-opacity hover:opacity-85"
                style={{ color: "var(--pt-text)" }}
              >
                <Mail size={18} style={{ color: "var(--pt-accent)" }} aria-hidden="true" />
                <div className="min-w-0">
                  <div className="text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
                    Email
                  </div>
                  <div className="truncate font-mono text-[12.5px]">{CREATOR_LINKS.email}</div>
                </div>
              </a>

              <a
                href={CREATOR_LINKS.github}
                target="_blank"
                rel="noreferrer"
                className="pt-subcard flex items-center justify-between gap-2 p-3.5 font-medium transition-opacity hover:opacity-85"
                style={{ color: "var(--pt-text)" }}
              >
                <div className="flex min-w-0 items-center gap-3">
                  <Github size={18} style={{ color: "var(--pt-accent)" }} aria-hidden="true" />
                  <div className="min-w-0">
                    <div className="text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
                      GitHub
                    </div>
                    <div className="truncate font-mono text-[12.5px]">@Prometheus-Blaze</div>
                  </div>
                </div>
                <ExternalLink size={14} style={{ color: "var(--pt-text-muted)" }} aria-hidden="true" />
              </a>

              <a
                href={CREATOR_LINKS.linkedin}
                target="_blank"
                rel="noreferrer"
                className="pt-subcard flex items-center justify-between gap-2 p-3.5 font-medium transition-opacity hover:opacity-85"
                style={{ color: "var(--pt-text)" }}
              >
                <div className="flex min-w-0 items-center gap-3">
                  <Linkedin size={18} style={{ color: "var(--pt-accent)" }} aria-hidden="true" />
                  <div className="min-w-0">
                    <div className="text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
                      LinkedIn
                    </div>
                    <div className="truncate font-mono text-[12.5px]">in/aditya-tomar-547-spa</div>
                  </div>
                </div>
                <ExternalLink size={14} style={{ color: "var(--pt-text-muted)" }} aria-hidden="true" />
              </a>

              <a
                href={CREATOR_LINKS.vercel}
                target="_blank"
                rel="noreferrer"
                className="pt-subcard flex items-center justify-between gap-2 p-3.5 font-medium transition-opacity hover:opacity-85"
                style={{ color: "var(--pt-text)" }}
              >
                <div className="flex min-w-0 items-center gap-3">
                  <Globe size={18} style={{ color: "var(--pt-accent)" }} aria-hidden="true" />
                  <div className="min-w-0">
                    <div className="text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
                      Vercel
                    </div>
                    <div className="truncate font-mono text-[12.5px]">prometheus-blaze</div>
                  </div>
                </div>
                <ExternalLink size={14} style={{ color: "var(--pt-text-muted)" }} aria-hidden="true" />
              </a>

              <a
                href={CREATOR_LINKS.repo}
                target="_blank"
                rel="noreferrer"
                className="pt-subcard flex items-center justify-between gap-2 p-3.5 font-medium transition-opacity hover:opacity-85"
                style={{ color: "var(--pt-text)" }}
              >
                <div className="flex min-w-0 items-center gap-3">
                  <Compass size={18} style={{ color: "var(--pt-accent)" }} aria-hidden="true" />
                  <div className="min-w-0">
                    <div className="text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
                      Source Code
                    </div>
                    <div className="truncate font-mono text-[12.5px]">Prometheus-Blaze/PulseTrace</div>
                  </div>
                </div>
                <ExternalLink size={14} style={{ color: "var(--pt-text-muted)" }} aria-hidden="true" />
              </a>
            </div>
          </div>
        </Panel>
      </section>

      <footer
        className="flex flex-wrap items-center justify-between gap-2 border-t pt-4 pb-6 font-mono text-[12.5px]"
        style={{ borderColor: "var(--pt-border)", color: "var(--pt-text-muted)" }}
      >
        <span>Built on chai, 8 GB RAM, questionable sleep, and refusing to pay a cloud bill.</span>
        <button
          type="button"
          onClick={() => setBadgeTaps((c) => c + 1)}
          className="cursor-pointer font-semibold hover:underline"
          style={{ color: "var(--pt-accent)" }}
        >
          by admin Aditya Tomar
        </button>
      </footer>
    </div>
  );
}
