// k6 smoke load profile for PulseTrace Enterprise (requires optional `k6` binary).
// Usage: k6 run -e BASE_URL=http://127.0.0.1:8000 -e BEARER_TOKEN=... infra/load/k6_smoke.js
import http from "k6/http";
import { check, sleep } from "k6";

export const options = {
  vus: 5,
  duration: "20s",
  thresholds: {
    http_req_failed: ["rate<0.02"],
    http_req_duration: ["p(95)<500"],
  },
};

const BASE = __ENV.BASE_URL || "http://127.0.0.1:8000";
const TOKEN = __ENV.BEARER_TOKEN || "";

export default function () {
  const headers = TOKEN ? { Authorization: `Bearer ${TOKEN}` } : {};
  const health = http.get(`${BASE}/api/v1/health`);
  check(health, { "health 200": (r) => r.status === 200 });

  if (TOKEN) {
    const metrics = http.get(`${BASE}/api/v1/telemetry/metrics?window_minutes=15`, { headers });
    check(metrics, { "metrics 200": (r) => r.status === 200 });
    const platform = http.get(`${BASE}/api/v1/platform/health`, { headers });
    check(platform, { "platform 200": (r) => r.status === 200 });
  }
  sleep(0.3);
}
