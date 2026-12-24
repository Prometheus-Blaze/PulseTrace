import {
  ArrowRight,
  CheckCircle2,
  Circle,
  Compass,
  ExternalLink,
  Github,
  Globe,
  Instagram,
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
  liveApp: "https://pulsetrace-topaz.vercel.app",
  // Drop your exact LinkedIn & Instagram profile URLs here once shared.
  linkedin: "",
  instagram: "",
};

const TOUR_STORAGE_KEY = "pt-guide-checklist-v1";

interface PageGuide {
  title: string;
  path: string;
  group: string;
  short: string;
  whenToOpen: string;
  firstThingToTry: string;
}

const ALL_PAGES: PageGuide[] = [
  {
    title: "Command Centre",
    path: "/",
    group: "Main Workspace",
    short:
      "The home screen. Shows in 5 seconds if the fake company is healthy, if anything is broken, and what just happened.",
    whenToOpen: "First thing you check whenever you land on the site.",
    firstThingToTry:
      "Look at the 8 big boxes at the top (Active Faults, Open Incidents, Success Rate). Scroll down to Service Health Matrix to see which service is slowest right now.",
  },
  {
    title: "Simulation Lab",
    path: "/simulation-lab",
    group: "Main Workspace",
    short:
      "The fun part. A playground where you push fake customer orders through the system, break a service on purpose, spot the damage, fix it, and check if things went back to normal.",
    whenToOpen: "When you want to watch PulseTrace catch a real problem instead of staring at idle charts.",
    firstThingToTry:
      "If you're signed in as Admin, run the 4-step Guided Experiment (Inject Payment DB Delay → Detect → Deactivate → Verify). If you're in Guest mode, browse the 68-scenario catalogue at the bottom (47 actually run!).",
  },
  {
    title: "Observability",
    path: "/observability",
    group: "Main Workspace",
    short:
      "The magnifying glass. Raw request speeds, charts over time, error rates, and individual step-by-step records (spans) of what every app did.",
    whenToOpen: "When Command Centre says something is slow and you want actual proof instead of guessing.",
    firstThingToTry:
      "Switch the time window (5m / 15m / 1h), filter by payment-service, and click between the Spans, OTLP Metrics, and OTLP Logs tabs.",
  },
  {
    title: "Live Topology",
    path: "/cmdb",
    group: "Main Workspace",
    short:
      "Basically Google Maps for our servers. Every box is an app or database, every arrow shows who calls who. If payment-service trips, you can immediately see who else feels the hit.",
    whenToOpen: "When you want to answer 'okay, this one box broke — what else gets wrecked because of it?'",
    firstThingToTry:
      "Click payment-service in the map and read the Node Inspector panel: Upstream = who calls it, Downstream = what it depends on.",
  },
  {
    title: "Business Processes",
    path: "/processes",
    group: "Main Workspace",
    short:
      "Shows actual business workflows step by step instead of random server jargon. Four flows: Order-to-Cash (getting paid), Procure-to-Pay (buying supplies), Record-to-Report (accounting), Plan-to-Produce (making stuff).",
    whenToOpen: "When you want to trace one specific order or invoice from start to finish.",
    firstThingToTry:
      "Click any transaction row (like ORD-...) to see every stage it passed through and how many milliseconds each step took.",
  },
  {
    title: "Incidents & Alerts",
    path: "/incidents",
    group: "Fixing Things",
    short:
      "When something actually breaks, PulseTrace groups noisy repeat warnings into one clean Incident card and explains what it thinks caused the mess (and shows the receipts).",
    whenToOpen: "Whenever a red/orange incident shows up on Command Centre.",
    firstThingToTry:
      "Open INC-0002 (or whichever incident is listed), read 'Explainable Root-Cause Analysis', and notice how it separates hard facts from guesses.",
  },
  {
    title: "Problem Records",
    path: "/problems",
    group: "Fixing Things",
    short:
      "Incidents are one-off fires. Problems are 'yo, why does this same fire keep happening every Tuesday?' This page tracks the root fix and temporary workarounds.",
    whenToOpen: "After the same service breaks multiple times.",
    firstThingToTry:
      "Check any known-error code (like KE-...) and how incidents link back to one underlying problem.",
  },
  {
    title: "Change Management",
    path: "/changes",
    group: "Fixing Things",
    short:
      "Every time someone updates code, tweaks a database, or ships a release, it gets logged here — and someone with permission has to approve it first. Super handy because 70% of outages start right after a deploy.",
    whenToOpen: "Right after an outage starts — first question in tech is always 'did someone just push something?'",
    firstThingToTry:
      "Compare the timestamp of the latest Deployed change against the timestamp of an open incident.",
  },
  {
    title: "Runbooks & SOPs",
    path: "/runbooks",
    group: "Fixing Things",
    short:
      "Step-by-step cheat sheets for fixing known issues safely — so nobody panics and deletes the wrong table at 3am. Only pre-approved actions can run; random shell commands are blocked.",
    whenToOpen: "When an incident happens and you want the approved playbook to handle it.",
    firstThingToTry:
      "Read a runbook's risk level, steps, and prerequisites to see how approval gates work.",
  },
  {
    title: "PulseQL AI",
    path: "/pulseql",
    group: "Ask & Measure",
    short:
      "A super-locked-down search language (PulseQL) plus an AI helper box. Type what you want to check, it turns it into a safe read-only query, runs it, and shows the exact SQL it compiled.",
    whenToOpen: "When you want fast answers without clicking through 6 different tables.",
    firstThingToTry:
      "Click one of the Preset buttons (#1-#5) and hit Compile & Execute PulseQL. Notice the badge clearly tells you whether a live LLM is connected or if it's running in honest deterministic rule mode.",
  },
  {
    title: "Analytics & SLOs",
    path: "/analytics",
    group: "Ask & Measure",
    short:
      "The report card. Tracks how fast bugs get caught (MTTD) and fixed (MTTR), whether reliability promises (SLOs/SLAs) are being kept, and runs the Benchmark v3 test suite that grades PulseTrace's own detector & root-cause engine.",
    whenToOpen: "When you want proof, numbers, error budgets, or to export a CSV.",
    firstThingToTry:
      "Toggle between Executive View and Engineering View, then check the Scientific Scenario Benchmark Suite dropdown (v1, v2, v3).",
  },
  {
    title: "Platform Health",
    path: "/platform-health",
    group: "Under the Hood",
    short:
      "Who watches the watcher? This page checks if PulseTrace itself is healthy — API speed, Postgres ping, Redis status, retention policies — and keeps its own stats separate so it never messes up Northstar's charts.",
    whenToOpen: "If the dashboard itself feels slow, or you want to verify Postgres + Redis are both green.",
    firstThingToTry:
      "Check the Three-Domain Telemetry Isolation table: pulsetrace_internal is marked NO · ISOLATED so it never pollutes Northstar alerts.",
  },
  {
    title: "Jobs & Automation",
    path: "/jobs",
    group: "Under the Hood",
    short:
      "Tracks background tasks that run on schedules (like nightly cleanups, billing sweeps, and burst reconciliation runs).",
    whenToOpen: "When data looks stale or a scheduled job came back PARTIAL / FAILED.",
    firstThingToTry:
      "Check the latest O2C_RECONCILIATION_BURST row and hover its summary to see counts.",
  },
  {
    title: "Integrations",
    path: "/integrations",
    group: "Under the Hood",
    short:
      "Shows messages flying between services (like 'order.completed'). Uses an outbox pattern so messages don't silently vanish if another service hiccups — failed ones land in DLQ (dead-letter queue) instead of disappearing.",
    whenToOpen: "When an order finished in one service but the next service never got the memo.",
    firstThingToTry:
      "Look at the Status column: DELIVERED = made it through, DLQ = stuck waiting for inspection/retry.",
  },
  {
    title: "Audit Log",
    path: "/audit",
    group: "Under the Hood",
    short:
      "The receipts. Every login, fault injection, incident update, and query is written here and chained together with SHA-256 math hashes. If anyone secretly edits an old row in the database, Verify Chain Integrity catches it.",
    whenToOpen: "When you want to prove who did what and when — or test the hash-chain check.",
    firstThingToTry:
      "Click Verify Chain Integrity at the top right, or hit Export NDJSON to download a signed-digest copy.",
  },
  {
    title: "Users & RBAC",
    path: "/users",
    group: "Under the Hood",
    short:
      "Admin-only screen for managing accounts across 11 enterprise roles (from Executive Read-Only up to Enterprise Administrator), rotating session tokens, and changing your password.",
    whenToOpen: "When you're signed in as Admin and want to rotate credentials or add a role-scoped user.",
    firstThingToTry:
      "Hidden automatically in Guest/Read-Only mode — that's backend RBAC working for real, not just hiding a button.",
  },
  {
    title: "Env & Roadmap",
    path: "/roadmap",
    group: "Under the Hood",
    short:
      "The honest status board. Tells you clearly what runs live right here vs what's meant for local/Docker/external tools (no pretending fake features exist).",
    whenToOpen: "Whenever you're curious why a feature says optional or external.",
    firstThingToTry:
      "Check the difference between the free-tier hosted setup and the full 13-container local runner.",
  },
];

const GLOSSARY: Array<{ term: string; plain: string }> = [
  {
    term: "p50 / p95 / p99 latency",
    plain:
      "Fancy way of talking about speed. p50 = normal/median request. p95 = 95 out of 100 requests were faster than this (catches slow spikes way better than plain averages). p99 = the slowest 1%.",
  },
  {
    term: "Span & Trace",
    plain:
      "Think of a restaurant order. The whole trip (order → kitchen → plate → bill) is a Trace. Each individual step (kitchen cooking = 400ms) is a Span.",
  },
  {
    term: "CMDB / Topology",
    plain:
      "Fancy corporate name for a map of what apps, databases, and services exist and which ones depend on each other.",
  },
  {
    term: "SLO / SLA / Error Budget",
    plain:
      "SLO = the promise our team sets ('99.5% of payments work'). SLA = the promise with a customer/contract. Error budget = how much room for tiny failures is left before we break that promise.",
  },
  {
    term: "Outbox & DLQ",
    plain:
      "Outbox = save the message in your DB before sending it so it never vanishes if the network blinks. DLQ (Dead-Letter Queue) = the holding bin for messages that kept failing so a human can fix & replay them.",
  },
  {
    term: "Incident vs Problem",
    plain:
      "Incident = 'the payment service is slow RIGHT NOW, stop the bleeding.' Problem = 'this is the 4th time it happened this month, fix the real root bug.'",
  },
  {
    term: "RCA (Root-Cause Analysis)",
    plain:
      "Detective work. Looking at timings, call paths, errors, and recent changes to figure out what actually broke first (not just who screamed loudest).",
  },
  {
    term: "RBAC (11 roles)",
    plain:
      "Role-Based Access Control. Rules checked on the backend server deciding who can just look (Guest / Executive Read-Only) vs who can approve changes, inject faults, or manage users.",
  },
  {
    term: "PulseQL",
    plain:
      "A tiny safe query language I built so you (or an AI) can ask read-only questions without letting anyone run raw DROP TABLE SQL.",
  },
  {
    term: "SHA-256 Audit Chain",
    plain:
      "Each log row stores a math fingerprint of the row right before it. Edit any old row behind the scenes and every fingerprint after it stops matching.",
  },
  {
    term: "Idempotency",
    plain:
      "Clicking 'Pay' twice by accident shouldn't charge your card twice. Same thing here for orders, payments, and messages.",
  },
  {
    term: "Serverless Demo Mode",
    plain:
      "On Vercel's free tier ($0/mo), you can't run 13 always-on Docker containers 24/7. So the live website runs realistic 8-order bursts directly into real Neon Postgres while honoring active faults. The full 13-service HTTP mesh runs locally or in Docker.",
  },
];

const CHECKLIST_STEPS = [
  "Read the top 3 boxes on this page so you know what PulseTrace is trying to solve.",
  "Open Command Centre and check if any incidents or red/orange services are showing.",
  "Head to Business Processes and click one order to trace every step it went through.",
  "Click Live Topology and select payment-service to see what depends on it.",
  "Open Observability and compare p50 vs p95 speed on the services table.",
  "Go to Incidents & Alerts, open an incident, and read the Root-Cause Analysis card.",
  "Open Simulation Lab and browse the 68-scenario catalogue (filter by database or compound).",
  "Visit PulseQL AI, click a preset button, and run a safe read-only query.",
  "Open Platform Health and confirm both PostgreSQL and Redis say ready.",
  "Open Audit Log and click Verify Chain Integrity to watch the SHA-256 check run live.",
];

export function GuidePage() {
  const [checked, setChecked] = useState<boolean[]>(() => {
    if (typeof window === "undefined") return CHECKLIST_STEPS.map(() => false);
    try {
      const saved = JSON.parse(window.localStorage.getItem(TOUR_STORAGE_KEY) ?? "null");
      if (Array.isArray(saved) && saved.length === CHECKLIST_STEPS.length) return saved;
    } catch {
      // ignore bad local storage
    }
    return CHECKLIST_STEPS.map(() => false);
  });
  const [eggClicks, setEggClicks] = useState(0);
  const eggUnlocked = eggClicks >= 5;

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
        title="Start Here — The No-Jargon PulseTrace Guide"
        subtitle="Everything on this site explained in normal human language so you don't need an SAP manual or 5 years of SRE trauma to figure it out."
        actions={
          <button
            type="button"
            onClick={() => setEggClicks((c) => c + 1)}
            className="pt-btn pt-btn-secondary font-mono text-[12px]"
            title="Just an innocent author badge... definitely don't click it 5 times."
          >
            <Sparkles size={14} aria-hidden="true" />
            by admin Aditya Tomar
          </button>
        }
      />

      {eggUnlocked ? (
        <div
          role="status"
          className="rounded-md border p-4 font-mono text-[13px]"
          style={{
            backgroundColor: "var(--pt-ok-bg)",
            borderColor: "var(--pt-ok-border)",
            color: "var(--pt-ok)",
          }}
        >
          <strong>// easter egg unlocked (+10 SRE XP)</strong>
          <p className="mt-1 font-sans text-[13.5px]" style={{ color: "var(--pt-text)" }}>
            Okay you actually clicked my name 5 times. Respect. Fun fact: this whole site runs
            live on real Postgres + Redis for literally <strong>$0/month</strong> because I
            refused to hand a cloud bill over just to host a portfolio project. If you're hiring or
            just snooping around, scroll down to the bottom and say hi.
          </p>
        </div>
      ) : null}

      {/* Jump nav */}
      <div className="flex flex-wrap gap-2 text-[12.5px]">
        {[
          ["#what-is-this", "What is this?"],
          ["#quick-checklist", `10-Step Tour (${doneCount}/${CHECKLIST_STEPS.length})`],
          ["#panic-card", "Panic Cheat Sheet"],
          ["#every-page", "Every Page Explained"],
          ["#glossary", "Jargon Translator"],
          ["#honest-box", "Real vs Fake"],
          ["#dev-confessions", "Dev Notes & Eggs"],
          ["#about-creator", "About Aditya"],
        ].map(([href, label]) => (
          <a
            key={href}
            href={href}
            className="rounded border px-3 py-1.5 font-medium transition-colors hover:opacity-85"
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
          title="Okay, real talk — what even is PulseTrace?"
          subtitle="If you read only one box on this page, read this one."
        >
          <div className="space-y-3 text-[14px] leading-relaxed" style={{ color: "var(--pt-text-secondary)" }}>
            <p>
              Most monitoring dashboards are annoying. A database gets slow and the dashboard just
              starts yelling <span className="font-mono font-semibold">CPU HIGH! DB LATENCY!</span>{" "}
              Cool, thanks bro, now tell me what actually broke for real people.
            </p>
            <p>
              <strong>PulseTrace connects technical glitches to actual business damage.</strong>{" "}
              Inside here lives a fictional manufacturing company called{" "}
              <strong>Northstar Industrial Group</strong> (100% fake data, zero real customers or
              cards). When something slows down — say the payment database starts dragging by 650ms
              — PulseTrace doesn't just fire a vague red alert. It figures out:
            </p>
            <ul className="list-disc space-y-1 pl-6">
              <li>Which exact service started the mess (not just the innocent app waiting on it).</li>
              <li>Which business flow got hit (Orders, Supplies, Accounting, or Factory Production).</li>
              <li>Which exact order IDs got slowed down or stuck.</li>
              <li>What evidence actually backs up that conclusion (facts separated from guesses).</li>
              <li>Who owns it, what recent update might be related, and what fix guide to follow.</li>
            </ul>
            <p>
              And if you're reading this right after finishing school or switching into tech: you
              don't need to memorize corporate buzzwords first. Everything in this guide translates
              the big words into normal English.
            </p>
          </div>
        </Panel>
      </section>

      <section id="quick-checklist" className="scroll-mt-6">
        <Panel
          title={`10-Step Interactive Tour (${doneCount}/${CHECKLIST_STEPS.length} done)`}
          subtitle="Click items as you explore the site — your progress saves right in your browser."
          actions={
            doneCount > 0 ? (
              <button
                type="button"
                onClick={() => setChecked(CHECKLIST_STEPS.map(() => false))}
                className="pt-btn pt-btn-secondary pt-btn-sm"
              >
                Reset Checklist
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
              🎉 Boom — you officially know PulseTrace better than most people know their own Jira
              board.
            </div>
          ) : null}
        </Panel>
      </section>

      <section id="panic-card" className="scroll-mt-6">
        <Panel
          title="The Panic-Button Cheat Sheet"
          subtitle="Real-world questions people ask during an outage and literally where to click."
        >
          <div className="grid gap-3 md:grid-cols-2">
            {[
              {
                q: "“Bro, checkout feels super slow — what happened?”",
                a: "1) Command Centre → check Service Health Matrix. 2) Incidents & Alerts → read Root-Cause Analysis. 3) Change Management → check if someone just deployed code.",
              },
              {
                q: "“Which customer orders actually got messed up?”",
                a: "1) Business Processes → click Order-to-Cash. 2) Search any ORD-... or check the failed/slow list in Incidents → Observed Business Process Impact.",
              },
              {
                q: "“If inventory goes down, what else explodes?”",
                a: "Live Topology → click inventory-service → read Upstream Impact. Those are the apps that break when inventory sneezes.",
              },
              {
                q: "“Did someone tamper with the history or fake logs?”",
                a: "Audit Log → Verify Chain Integrity. Every event has a SHA-256 hash linked to the event before it.",
              },
            ].map((item) => (
              <div key={item.q} className="pt-subcard p-3.5 text-[13.5px]">
                <div className="font-semibold" style={{ color: "var(--pt-text)" }}>
                  {item.q}
                </div>
                <p className="mt-1.5 leading-relaxed" style={{ color: "var(--pt-text-muted)" }}>
                  {item.a}
                </p>
              </div>
            ))}
          </div>
        </Panel>
      </section>

      <section id="every-page" className="scroll-mt-6">
        <Panel
          title={`Every Single Page Explained (${ALL_PAGES.length} pages)`}
          subtitle="What it does, why it's here, and the first thing to click — with direct links."
        >
          <div className="grid gap-3 lg:grid-cols-2">
            {ALL_PAGES.map((pg) => (
              <div key={pg.path} className="pt-subcard flex flex-col justify-between p-4">
                <div>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-[15px]">{pg.title}</span>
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
                </div>
                <div className="mt-3 pt-2 border-t" style={{ borderColor: "var(--pt-border)" }}>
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

      <section id="glossary" className="scroll-mt-6">
        <Panel
          title="The No-Degree Jargon Translator"
          subtitle="Big enterprise words turned into normal sentences."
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

      <section id="honest-box" className="scroll-mt-6">
        <Panel
          title="Honest Talk: What's Real vs Fake vs Free-Tier?"
          subtitle="No buzzword smoke-and-mirrors."
        >
          <div className="grid gap-3 md:grid-cols-3 text-[13.5px]">
            <div className="pt-subcard p-3.5">
              <div className="font-bold" style={{ color: "var(--pt-ok)" }}>
                100% Real
              </div>
              <ul className="mt-2 list-disc space-y-1 pl-4" style={{ color: "var(--pt-text-secondary)" }}>
                <li>React 19 + FastAPI + SQLAlchemy + Alembic migrations</li>
                <li>Live Neon PostgreSQL 16 database</li>
                <li>Live Upstash Redis rate limiter</li>
                <li>HttpOnly + Secure cookie auth, CSRF check, 11-role RBAC</li>
                <li>SHA-256 hash-chained audit log & PulseQL AST compiler</li>
                <li>GitHub Actions CI running Postgres 16 & Docker builds</li>
              </ul>
            </div>
            <div className="pt-subcard p-3.5">
              <div className="font-bold" style={{ color: "var(--pt-warn)" }}>
                Synthetic / Fake On Purpose
              </div>
              <ul className="mt-2 list-disc space-y-1 pl-4" style={{ color: "var(--pt-text-secondary)" }}>
                <li>Northstar Industrial Group (made-up company)</li>
                <li>All customer names, orders, invoices & payments</li>
                <li>All injected faults stay strictly inside the sandbox</li>
                <li>Zero real credit cards or external customer APIs</li>
              </ul>
            </div>
            <div className="pt-subcard p-3.5">
              <div className="font-bold" style={{ color: "var(--pt-accent)" }}>
                Why Free-Tier Works Differently
              </div>
              <p className="mt-2 leading-relaxed" style={{ color: "var(--pt-text-secondary)" }}>
                Running 13 separate Docker containers 24/7 costs money. So on Vercel's $0 Hobby
                plan, clicking Start Simulation executes a bounded 8-order burst straight into real
                Postgres (still honoring injected faults!). If you want the full 13-service HTTP
                mesh, clone the GitHub repo and run it locally with one script.
              </p>
            </div>
          </div>
        </Panel>
      </section>

      <section id="dev-confessions" className="scroll-mt-6">
        <Panel
          title="3am Dev Confessions & Easter Eggs"
          subtitle="Stuff that actually happened while building this."
        >
          <div className="space-y-2.5 text-[13.5px]">
            <details className="pt-subcard p-3.5">
              <summary className="cursor-pointer font-semibold">
                Why is there a weird scrollbar note in the engineering history?
              </summary>
              <p className="mt-2" style={{ color: "var(--pt-text-muted)" }}>
                A nested scrollbar literally sat on top of the Execute buttons in the Scenario
                Catalogue and looked cursed. We hunted down every parent container until the whole
                table sat cleanly in normal page scroll at 1920px, 1366px, and 1280px.
              </p>
            </details>
            <details className="pt-subcard p-3.5">
              <summary className="cursor-pointer font-semibold">
                What bug did real PostgreSQL 16 catch that SQLite happily ignored?
              </summary>
              <p className="mt-2" style={{ color: "var(--pt-text-muted)" }}>
                SQLite doesn't care how long a VARCHAR is. PostgreSQL 16 immediately threw a tantrum
                because Alembic's default <code>version_num</code> column is 32 chars and one of our
                migration names was 33 chars long. Classic. Widened it to 128 and CI turned green.
              </p>
            </details>
            <details className="pt-subcard p-3.5">
              <summary className="cursor-pointer font-semibold">
                Why doesn't the AI box pretend to be ChatGPT when there's no API key?
              </summary>
              <p className="mt-2" style={{ color: "var(--pt-text-muted)" }}>
                Because faking an LLM response is lame. When no key is configured, it loudly says{" "}
                <code>deterministic_rule_mapper</code> and runs honest keyword-to-AST rules instead.
              </p>
            </details>
            <details className="pt-subcard p-3.5">
              <summary className="cursor-pointer font-semibold">
                Wait — did you actually try clicking “by admin Aditya Tomar” 5 times?
              </summary>
              <p className="mt-2" style={{ color: "var(--pt-text-muted)" }}>
                Scroll back up (or keep reading below) and give it a tap. <code>Ctrl+C</code>{" "}
                coffee, 8 GB RAM, and refusing to pay for hosting built all of this.
              </p>
            </details>
          </div>
        </Panel>
      </section>

      <section id="about-creator" className="scroll-mt-6">
        <Panel
          title="About the Creator"
          subtitle="Want to talk engineering, internships, collabs, or just roast my CSS?"
        >
          <div className="space-y-4 text-[14px] leading-relaxed" style={{ color: "var(--pt-text-secondary)" }}>
            <p>
              Built by <strong>Aditya Tomar</strong> (Prometheus-Blaze) — student, builder, and
              someone who got tired of toy CRUD portfolio apps and wanted to engineer a real
              enterprise operations platform from scratch without paying a dime for hosting.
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
                <div className="flex items-center gap-3 min-w-0">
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
                href={CREATOR_LINKS.vercel}
                target="_blank"
                rel="noreferrer"
                className="pt-subcard flex items-center justify-between gap-2 p-3.5 font-medium transition-opacity hover:opacity-85"
                style={{ color: "var(--pt-text)" }}
              >
                <div className="flex items-center gap-3 min-w-0">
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

              {CREATOR_LINKS.linkedin ? (
                <a
                  href={CREATOR_LINKS.linkedin}
                  target="_blank"
                  rel="noreferrer"
                  className="pt-subcard flex items-center justify-between gap-2 p-3.5 font-medium transition-opacity hover:opacity-85"
                  style={{ color: "var(--pt-text)" }}
                >
                  <div className="flex items-center gap-3 min-w-0">
                    <Linkedin size={18} style={{ color: "var(--pt-accent)" }} aria-hidden="true" />
                    <div className="min-w-0">
                      <div className="text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
                        LinkedIn
                      </div>
                      <div className="truncate font-mono text-[12.5px]">Aditya Tomar</div>
                    </div>
                  </div>
                  <ExternalLink size={14} style={{ color: "var(--pt-text-muted)" }} aria-hidden="true" />
                </a>
              ) : (
                <div className="pt-subcard flex items-center gap-3 p-3.5 opacity-80">
                  <Linkedin size={18} style={{ color: "var(--pt-text-muted)" }} aria-hidden="true" />
                  <div className="min-w-0">
                    <div className="text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
                      LinkedIn
                    </div>
                    <div className="text-[12.5px]" style={{ color: "var(--pt-text-muted)" }}>
                      Link pending — share URL to wire
                    </div>
                  </div>
                </div>
              )}

              {CREATOR_LINKS.instagram ? (
                <a
                  href={CREATOR_LINKS.instagram}
                  target="_blank"
                  rel="noreferrer"
                  className="pt-subcard flex items-center justify-between gap-2 p-3.5 font-medium transition-opacity hover:opacity-85"
                  style={{ color: "var(--pt-text)" }}
                >
                  <div className="flex items-center gap-3 min-w-0">
                    <Instagram size={18} style={{ color: "var(--pt-accent)" }} aria-hidden="true" />
                    <div className="min-w-0">
                      <div className="text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
                        Instagram
                      </div>
                      <div className="truncate font-mono text-[12.5px]">Instagram</div>
                    </div>
                  </div>
                  <ExternalLink size={14} style={{ color: "var(--pt-text-muted)" }} aria-hidden="true" />
                </a>
              ) : (
                <div className="pt-subcard flex items-center gap-3 p-3.5 opacity-80">
                  <Instagram size={18} style={{ color: "var(--pt-text-muted)" }} aria-hidden="true" />
                  <div className="min-w-0">
                    <div className="text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
                      Instagram
                    </div>
                    <div className="text-[12.5px]" style={{ color: "var(--pt-text-muted)" }}>
                      Link pending — share URL to wire
                    </div>
                  </div>
                </div>
              )}

              <a
                href={CREATOR_LINKS.repo}
                target="_blank"
                rel="noreferrer"
                className="pt-subcard flex items-center justify-between gap-2 p-3.5 font-medium transition-opacity hover:opacity-85"
                style={{ color: "var(--pt-text)" }}
              >
                <div className="flex items-center gap-3 min-w-0">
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
        <span>Built on coffee, 8 GB RAM, and refusing to pay a cloud bill.</span>
        <button
          type="button"
          onClick={() => setEggClicks((c) => c + 1)}
          className="cursor-pointer font-semibold hover:underline"
          style={{ color: "var(--pt-accent)" }}
        >
          by admin Aditya Tomar
        </button>
      </footer>
    </div>
  );
}
