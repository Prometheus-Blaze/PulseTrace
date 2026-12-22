import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { KeyRound, RefreshCw, UserPlus } from "lucide-react";
import { useState, type FormEvent } from "react";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { DataTable, type DataTableColumn } from "../components/DataTable";
import { useToast } from "../components/Toast";
import { ErrorBanner, PageHeader, Panel, StatusBadge } from "../components/ui";
import { api, type AuthUserProfile } from "../lib/api";
import { useAuth } from "../lib/auth";

export function UsersPage() {
  const qc = useQueryClient();
  const { notify } = useToast();
  const { user, supportedRoles, hasPermission, signInWithToken } = useAuth();
  const [email, setEmail] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [role, setRole] = useState("SRE Engineer");
  const [password, setPassword] = useState("");
  const [curPw, setCurPw] = useState("");
  const [newPw, setNewPw] = useState("");
  const [secNotice, setSecNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirmUser, setConfirmUser] = useState<AuthUserProfile | null>(null);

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
    onSuccess: (res) => {
      setError(null);
      setEmail("");
      setDisplayName("");
      setPassword("");
      notify(`Provisioned user ${res.email_synthetic} (${res.role}).`);
      qc.invalidateQueries({ queryKey: ["auth-users"] });
    },
    onError: (e: Error) => setError(e.message),
  });

  const toggleMut = useMutation({
    mutationFn: ({ id, is_active }: { id: number; is_active: boolean }) =>
      api.authUpdateUser(id, { is_active }),
    onSuccess: (_r, vars) => {
      setConfirmUser(null);
      notify(vars.is_active ? "User reactivated." : "User deactivated and sessions revoked.", "info");
      qc.invalidateQueries({ queryKey: ["auth-users"] });
    },
    onError: (e: Error) => {
      setConfirmUser(null);
      setError(e.message);
    },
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
      notify("Password rotated and old sessions invalidated.");
    },
    onError: (e: Error) => setError(e.message),
  });

  const rotateSessMut = useMutation({
    mutationFn: api.authRotateSession,
    onSuccess: (res) => {
      setError(null);
      signInWithToken(res.access_token, res.user);
      setSecNotice("Bearer session token rotated; previous token invalidated immediately.");
      notify("Bearer session token rotated.");
    },
    onError: (e: Error) => setError(e.message),
  });

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    upsertMut.mutate();
  };

  const userCols: DataTableColumn<AuthUserProfile>[] = [
    {
      key: "email",
      header: "Synthetic Email",
      minWidth: 220,
      sortValue: (u) => u.email_synthetic,
      render: (u) => <span className="font-mono font-semibold">{u.email_synthetic}</span>,
    },
    {
      key: "display_name",
      header: "Display Name",
      minWidth: 160,
      sortValue: (u) => u.display_name,
      render: (u) => u.display_name,
    },
    {
      key: "role",
      header: "Enterprise Role",
      minWidth: 190,
      sortValue: (u) => u.role,
      render: (u) => <span className="font-mono text-[12px]">{u.role}</span>,
    },
    {
      key: "password",
      header: "Password",
      minWidth: 145,
      render: (u) => (
        <span className="font-mono text-[12px]" style={{ color: "var(--pt-text-muted)" }}>
          {u.has_password ? "Configured (scrypt)" : "Unset"}
        </span>
      ),
    },
    {
      key: "status",
      header: "Status",
      minWidth: 115,
      sortValue: (u) => (u.is_active ? "OK" : "STOPPED"),
      render: (u) => <StatusBadge status={u.is_active ? "OK" : "STOPPED"} />,
    },
    {
      key: "action",
      header: "Action",
      align: "right",
      minWidth: 125,
      render: (u) => (
        <button
          type="button"
          onClick={() =>
            u.is_active
              ? setConfirmUser(u)
              : toggleMut.mutate({ id: u.id, is_active: true })
          }
          className="pt-btn pt-btn-secondary pt-btn-sm"
        >
          {u.is_active ? "Deactivate" : "Reactivate"}
        </button>
      ),
    },
  ];

  return (
    <div className="space-y-5">
      <PageHeader
        title="Enterprise Identity, Session Security & 11-Role RBAC"
        subtitle="Rotate your own credentials/session token or manage synthetic enterprise operators across 11 RBAC roles."
      />

      {error ? <ErrorBanner message={error} /> : null}
      {secNotice ? (
        <div
          role="status"
          className="rounded border px-3.5 py-2.5 text-[13.5px] font-medium"
          style={{
            backgroundColor: "var(--pt-ok-bg)",
            borderColor: "var(--pt-ok-border)",
            color: "var(--pt-ok)",
          }}
        >
          {secNotice}
        </div>
      ) : null}

      <Panel
        title="My Account Security · Password & Session Rotation"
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
            className="pt-btn pt-btn-secondary pt-btn-sm"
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
          className="grid gap-3 md:grid-cols-3"
        >
          <input
            type="password"
            required
            value={curPw}
            onChange={(e) => setCurPw(e.target.value)}
            placeholder="Current password"
            aria-label="Current password"
            className="pt-input"
          />
          <input
            type="password"
            required
            minLength={10}
            value={newPw}
            onChange={(e) => setNewPw(e.target.value)}
            placeholder="New password (min 10 chars)"
            aria-label="New password"
            className="pt-input"
          />
          <button
            type="submit"
            disabled={changePwMut.isPending}
            className="pt-btn pt-btn-success"
          >
            <KeyRound size={15} /> Change Password &amp; Revoke Old Tokens
          </button>
        </form>
      </Panel>

      {!canManage ? (
        <Panel title="Directory Administration Restricted">
          <div className="py-4 text-[13.5px]" style={{ color: "var(--pt-text-muted)" }}>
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
              <DataTable
                data={usersQuery.data ?? []}
                columns={userCols}
                rowKey={(u) => String(u.id)}
                searchPlaceholder="Filter users by email, name, or role..."
                searchText={(u) => `${u.email_synthetic} ${u.display_name} ${u.role}`}
                loading={usersQuery.isLoading}
                pageSize={10}
                emptyTitle="No provisioned users"
                ariaLabel="Provisioned Enterprise Users"
              />
            </Panel>
          </div>

          <div className="xl:col-span-4">
            <Panel title="Provision User / Set Password" subtitle="Zero default plaintext passwords">
              <form onSubmit={handleSubmit} className="space-y-3">
                <label className="block space-y-1">
                  <span className="pt-label">Synthetic Email</span>
                  <input
                    type="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="sre@northstar.example"
                    className="pt-input font-mono"
                  />
                </label>
                <label className="block space-y-1">
                  <span className="pt-label">Display Name</span>
                  <input
                    type="text"
                    required
                    value={displayName}
                    onChange={(e) => setDisplayName(e.target.value)}
                    placeholder="Alex Rivera (SRE)"
                    className="pt-input"
                  />
                </label>
                <div className="space-y-1">
                  <label htmlFor="provision-user-role" className="pt-label block">
                    Role
                  </label>
                  <select
                    id="provision-user-role"
                    value={role}
                    onChange={(e) => setRole(e.target.value)}
                    className="pt-select"
                  >
                    {supportedRoles.map((r) => (
                      <option key={r} value={r}>
                        {r}
                      </option>
                    ))}
                  </select>
                </div>
                <label className="block space-y-1">
                  <span className="pt-label">Password (min 10 chars)</span>
                  <input
                    type="password"
                    required
                    minLength={10}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    className="pt-input"
                  />
                </label>
                <button type="submit" disabled={upsertMut.isPending} className="pt-btn pt-btn-primary w-full">
                  <UserPlus size={15} /> Provision Enterprise User
                </button>
              </form>
            </Panel>
          </div>
        </div>
      )}

      <ConfirmDialog
        open={Boolean(confirmUser)}
        title={`Deactivate ${confirmUser?.email_synthetic ?? ""}?`}
        description="Deactivating this account immediately revokes all active bearer sessions for the user."
        confirmLabel="Confirm Deactivate"
        variant="warn"
        busy={toggleMut.isPending}
        onConfirm={() => confirmUser && toggleMut.mutate({ id: confirmUser.id, is_active: false })}
        onCancel={() => setConfirmUser(null)}
      />
    </div>
  );
}
