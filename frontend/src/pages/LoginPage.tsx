import { KeyRound, Network, ShieldCheck } from "lucide-react";
import { useState, type FormEvent } from "react";
import { ErrorBanner } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";

export function LoginPage() {
  const { bootstrapRequired, signInWithToken } = useAuth();
  const [email, setEmail] = useState("admin@northstar.example");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const res = bootstrapRequired
        ? await api.authBootstrap({ email_synthetic: email, password })
        : await api.authLogin({ email_synthetic: email, password });
      signInWithToken(res.access_token, res.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      className="flex min-h-screen items-center justify-center p-6"
      style={{ backgroundColor: "var(--pt-bg)", color: "var(--pt-text)" }}
    >
      <div
        className="w-full max-w-lg rounded border p-8 shadow-lg"
        style={{ backgroundColor: "var(--pt-surface)", borderColor: "var(--pt-border)" }}
      >
        <div className="flex items-center gap-3 border-b pb-5" style={{ borderColor: "var(--pt-border)" }}>
          <div className="flex h-11 w-11 items-center justify-center rounded bg-sky-600 text-white">
            <Network size={24} />
          </div>
          <div>
            <h1 className="text-2xl font-bold tracking-tight">PulseTrace Enterprise</h1>
            <p className="text-sm" style={{ color: "var(--pt-text-muted)" }}>
              Northstar Industrial Group · Identity &amp; RBAC Gateway
            </p>
          </div>
        </div>

        <div className="mt-5">
          {bootstrapRequired ? (
            <div className="mb-4 flex items-start gap-2 rounded border border-amber-500/40 bg-amber-500/10 p-3 text-sm text-amber-300">
              <ShieldCheck size={20} className="mt-0.5 shrink-0" />
              <div>
                <strong>Local Administrator Bootstrap Required:</strong> No credentials have been
                initialized yet in this sandbox. Set a strong password (minimum 10 characters) for{" "}
                <span className="font-mono">admin@northstar.example</span> to initialize your
                authenticated session.
              </div>
            </div>
          ) : (
            <p className="mb-4 text-sm" style={{ color: "var(--pt-text-muted)" }}>
              Authenticate with your synthetic enterprise credentials. Backend RBAC enforces permissions
              across all 11 operational roles.
            </p>
          )}

          {error ? <div className="mb-4"><ErrorBanner message={error} /></div> : null}

          <form onSubmit={handleSubmit} className="space-y-4">
            <label className="block">
              <span className="text-sm font-medium" style={{ color: "var(--pt-text-muted)" }}>
                Synthetic Enterprise Email
              </span>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="admin@northstar.example"
                className="mt-1 w-full rounded border px-3 py-2 font-mono text-base"
                style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
              />
            </label>

            <label className="block">
              <span className="text-sm font-medium" style={{ color: "var(--pt-text-muted)" }}>
                Password {bootstrapRequired ? "(New Admin Password, min 10 chars)" : ""}
              </span>
              <input
                type="password"
                required
                minLength={bootstrapRequired ? 10 : 1}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter synthetic password..."
                className="mt-1 w-full rounded border px-3 py-2 text-base"
                style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
              />
            </label>

            <button
              type="submit"
              disabled={busy}
              className="flex w-full cursor-pointer items-center justify-center gap-2 rounded bg-sky-600 px-4 py-2.5 text-base font-semibold text-white hover:bg-sky-700 disabled:opacity-50"
            >
              <KeyRound size={18} />
              {busy
                ? "Verifying..."
                : bootstrapRequired
                  ? "Initialize Enterprise Administrator & Sign In"
                  : "Sign In to PulseTrace"}
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}
