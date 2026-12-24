import { Eye, KeyRound, Network, ShieldCheck } from "lucide-react";
import { useState, type FormEvent } from "react";
import { ErrorBanner, PasswordInput } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";

export function LoginPage() {
  const { bootstrapRequired, signInWithToken } = useAuth();
  const [email, setEmail] = useState("admin@northstar.example");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [guestBusy, setGuestBusy] = useState(false);

  const handleGuestDemo = async () => {
    setError(null);
    setGuestBusy(true);
    try {
      const res = await api.authGuestDemo();
      signInWithToken(res.access_token, res.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Guest demo sign-in unavailable.");
    } finally {
      setGuestBusy(false);
    }
  };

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
        className="pt-card w-full max-w-md p-7"
        style={{ boxShadow: "var(--pt-shadow-md)" }}
      >
        <div
          className="flex items-center gap-3 border-b pb-4"
          style={{ borderColor: "var(--pt-border)" }}
        >
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded bg-sky-600 text-white">
            <Network size={22} aria-hidden="true" />
          </div>
          <div>
            <h1 className="text-[20px] font-bold tracking-tight">PulseTrace Enterprise</h1>
            <p className="text-[12.5px]" style={{ color: "var(--pt-text-muted)" }}>
              Northstar Industrial Group · Identity &amp; RBAC Gateway
            </p>
          </div>
        </div>

        <div className="mt-5">
          {bootstrapRequired ? (
            <div
              className="mb-4 flex items-start gap-2.5 rounded border p-3 text-[13px]"
              style={{
                backgroundColor: "var(--pt-warn-bg)",
                borderColor: "var(--pt-warn-border)",
                color: "var(--pt-warn)",
              }}
            >
              <ShieldCheck size={18} className="mt-0.5 shrink-0" aria-hidden="true" />
              <div>
                <strong>Local Administrator Bootstrap Required:</strong> No credentials have been
                initialized yet in this sandbox. Set a strong password (minimum 10 characters) for{" "}
                <span className="font-mono">admin@northstar.example</span> to initialize your
                authenticated session.
              </div>
            </div>
          ) : (
            <p className="mb-4 text-[13.5px]" style={{ color: "var(--pt-text-muted)" }}>
              Sign in with your account below, or hop straight in with read-only Guest access to
              take the tour and explore every page safely.
            </p>
          )}

          {error ? (
            <div className="mb-4">
              <ErrorBanner title="Sign-in failed:" message={error} />
            </div>
          ) : null}

          <form onSubmit={handleSubmit} className="space-y-4">
            <label className="block space-y-1">
              <span className="pt-label">Synthetic Enterprise Email</span>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="admin@northstar.example"
                className="pt-input font-mono"
              />
            </label>

            <label className="block space-y-1">
              <span className="pt-label">
                Password {bootstrapRequired ? "(New Admin Password, min 10 chars)" : ""}
              </span>
              <PasswordInput
                required
                minLength={bootstrapRequired ? 10 : 1}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter synthetic password..."
                autoComplete={bootstrapRequired ? "new-password" : "current-password"}
              />
            </label>

            <button
              type="submit"
              disabled={busy || guestBusy}
              className="pt-btn pt-btn-primary w-full py-2.5 text-[14px]"
            >
              <KeyRound size={16} aria-hidden="true" />
              {busy
                ? "Checking..."
                : bootstrapRequired
                  ? "Create Admin Account & Sign In"
                  : "Sign In to PulseTrace"}
            </button>
          </form>

          {!bootstrapRequired ? (
            <div
              className="mt-4 border-t pt-4"
              style={{ borderColor: "var(--pt-border)" }}
            >
              <button
                type="button"
                onClick={handleGuestDemo}
                disabled={busy || guestBusy}
                className="pt-btn pt-btn-secondary w-full py-2.5 text-[13.5px]"
              >
                <Eye size={16} aria-hidden="true" />
                {guestBusy ? "Opening Guest View..." : "Continue as Guest (Read-Only Tour)"}
              </button>
              <p
                className="mt-2 text-center text-[12px]"
                style={{ color: "var(--pt-text-muted)" }}
              >
                Guest mode lets you view everything and take the full guide without changing any
                data. Admin passwords stay 10+ chars for security.
              </p>
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}
