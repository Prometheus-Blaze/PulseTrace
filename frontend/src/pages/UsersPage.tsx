import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { KeyRound, RefreshCw, UserPlus } from "lucide-react";
import { useState, type FormEvent } from "react";
import { ErrorBanner, Panel, StatusBadge } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";

export function UsersPage() {
  const qc = useQueryClient();
  const { user, supportedRoles, hasPermission, signInWithToken } = useAuth();
  const [email, setEmail] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [role, setRole] = useState("SRE Engineer");
  const [password, setPassword] = useState("");
  const [curPw, setCurPw] = useState("");
  const [newPw, setNewPw] = useState("");
  const [secNotice, setSecNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const canManage = hasPermission("users:manage");

  const usersQuery = useQuery({
    queryKey: ["auth-users"],
    queryFn: api.authUsers,
    enabled: canManage,
  });

  const upsertMut = useMutation({
    mutationFn: () =>
      api.authCreateUser({
        email_synthetic: email,
        display_name: displayName,
        role,
        password,
      }),
    onSuccess: () => {
      setError(null);
      setEmail("");
      setDisplayName("");
      setPassword("");
      qc.invalidateQueries({ queryKey: ["auth-users"] });
    },
    onError: (e: Error) => setError(e.message),
  });

  const toggleMut = useMutation({
    mutationFn: ({ id, is_active }: { id: number; is_active: boolean }) =>
      api.authUpdateUser(id, { is_active }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["auth-users"] }),
    onError: (e: Error) => setError(e.message),
  });

  const changePwMut = useMutation({
    mutationFn: () => api.authChangePassword({ current_password: curPw, new_password: newPw }),
    onSuccess: (res) => {
      setError(null);
      setCurPw("");
      setNewPw("");
      signInWithToken(res.access_token, res.user);
      setSecNotice(
        `Password updated and ${res.revoked_prior_sessions} prior session(s) revoked cleanly.`
      );
    },
    onError: (e: Error) => setError(e.message),
  });

  const rotateSessMut = useMutation({
    mutationFn: api.authRotateSession,
    onSuccess: (res) => {
      setError(null);
      signInWithToken(res.access_token, res.user);
      setSecNotice("Bearer session token rotated; previous token invalidated immediately.");
    },
    onError: (e: Error) => setError(e.message),
  });

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    upsertMut.mutate();
  };

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-3xl font-bold tracking-tight">
          Enterprise Identity, Session Security &amp; 11-Role RBAC
        </h1>
        <p className="mt-0.5 text-base" style={{ color: "var(--pt-text-muted)" }}>
          Rotate your own credentials/session token or manage synthetic enterprise operators across 11 RBAC roles.
        </p>
      </div>

      {error ? <ErrorBanner message={error} /> : null}
      {secNotice ? (
        <div className="rounded border border-emerald-500/40 bg-emerald-500/10 p-3 text-sm text-emerald-300">
          {secNotice}
        </div>
      ) : null}

      <Panel
        title="My Account Security · Password &amp; Session Rotation"
        subtitle={
          user
            ? `Signed in as ${user.email_synthetic} · Role: ${user.role} (${user.permissions.length} granted scopes)`
            : ""
        }
        actions={
          <button
            type="button"
            onClick={() => rotateSessMut.mutate()}
            disabled={rotateSessMut.isPending}
            className="inline-flex items-center gap-1.5 rounded border px-3 py-1.5 text-sm font-semibold hover:bg-slate-800 disabled:opacity-50"
            style={{ borderColor: "var(--pt-border)" }}
          >
            <RefreshCw size={14} /> Rotate Bearer Session
          </button>
        }
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            changePwMut.mutate();
          }}
          className="grid gap-3 sm:grid-cols-3 text-sm"
        >
          <input
            type="password"
            required
            value={curPw}
            onChange={(e) => setCurPw(e.target.value)}
            placeholder="Current password"
            className="rounded border px-3 py-1.5"
            style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
          />
          <input
            type="password"
            required
            minLength={10}
            value={newPw}
            onChange={(e) => setNewPw(e.target.value)}
            placeholder="New password (min 10 chars)"
            className="rounded border px-3 py-1.5"
            style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
          />
          <button
            type="submit"
            disabled={changePwMut.isPending}
            className="inline-flex items-center justify-center gap-1.5 rounded bg-emerald-600 px-3 py-1.5 font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
          >
            <KeyRound size={15} /> Change Password &amp; Revoke Old Tokens
          </button>
        </form>
      </Panel>

      {!canManage ? (
        <Panel title="Directory Administration Restricted">
          <div className="py-4 text-sm" style={{ color: "var(--pt-text-muted)" }}>
            Provisioning and role reassignment require <strong>Enterprise Administrator</strong> permissions (`users:manage`).
          </div>
        </Panel>
      ) : (
        <div className="grid gap-5 xl:grid-cols-12">
          <div className="xl:col-span-8">
            <Panel
              title="Provisioned Enterprise Users"
              subtitle={`${(usersQuery.data ?? []).length} accounts`}
            >
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead>
                    <tr
                      className="border-b"
                      style={{ borderColor: "var(--pt-border)", color: "var(--pt-text-muted)" }}
                    >
                      <th className="py-2 pr-3">Synthetic Email</th>
                      <th className="py-2 pr-3">Display Name</th>
                      <th className="py-2 pr-3">Enterprise Role</th>
                      <th className="py-2 pr-3">Password</th>
                      <th className="py-2 pr-3">Status</th>
                      <th className="py-2">Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(usersQuery.data ?? []).map((u) => (
                      <tr
                        key={u.id}
                        className="border-b last:border-b-0"
                        style={{ borderColor: "var(--pt-border)" }}
                      >
                        <td className="py-2 pr-3 font-mono font-semibold">{u.email_synthetic}</td>
                        <td className="py-2 pr-3">{u.display_name}</td>
                        <td className="py-2 pr-3 font-mono text-xs">{u.role}</td>
                        <td className="py-2 pr-3 font-mono text-xs">
                          {u.has_password ? "Configured (scrypt)" : "Unset"}
                        </td>
                        <td className="py-2 pr-3">
                          <StatusBadge status={u.is_active ? "OK" : "STOPPED"} />
                        </td>
                        <td className="py-2">
                          <button
                            type="button"
                            onClick={() => toggleMut.mutate({ id: u.id, is_active: !u.is_active })}
                            className="text-xs font-medium text-sky-400 hover:underline"
                          >
                            {u.is_active ? "Deactivate" : "Reactivate"}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Panel>
          </div>

          <div className="xl:col-span-4">
            <Panel title="Provision User / Set Password" subtitle="Zero default plaintext passwords">
              <form onSubmit={handleSubmit} className="space-y-3 text-sm">
                <label className="block">
                  <span style={{ color: "var(--pt-text-muted)" }}>Synthetic Email</span>
                  <input
                    type="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="sre@northstar.example"
                    className="mt-1 w-full rounded border px-2.5 py-1.5 font-mono"
                    style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
                  />
                </label>
                <label className="block">
                  <span style={{ color: "var(--pt-text-muted)" }}>Display Name</span>
                  <input
                    type="text"
                    required
                    value={displayName}
                    onChange={(e) => setDisplayName(e.target.value)}
                    placeholder="Alex Rivera (SRE)"
                    className="mt-1 w-full rounded border px-2.5 py-1.5"
                    style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
                  />
                </label>
                <label className="block">
                  <span style={{ color: "var(--pt-text-muted)" }}>Role</span>
                  <select
                    value={role}
                    onChange={(e) => setRole(e.target.value)}
                    className="mt-1 w-full rounded border px-2.5 py-1.5"
                    style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
                  >
                    {supportedRoles.map((r) => (
                      <option key={r} value={r}>
                        {r}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="block">
                  <span style={{ color: "var(--pt-text-muted)" }}>Password (min 10 chars)</span>
                  <input
                    type="password"
                    required
                    minLength={10}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    className="mt-1 w-full rounded border px-2.5 py-1.5"
                    style={{ backgroundColor: "var(--pt-bg)", borderColor: "var(--pt-border)" }}
                  />
                </label>
                <button
                  type="submit"
                  disabled={upsertMut.isPending}
                  className="flex w-full items-center justify-center gap-1.5 rounded bg-sky-600 px-3 py-2 font-semibold text-white hover:bg-sky-700"
                >
                  <UserPlus size={16} /> Provision Enterprise User
                </button>
              </form>
            </Panel>
          </div>
        </div>
      )}
    </div>
  );
}
