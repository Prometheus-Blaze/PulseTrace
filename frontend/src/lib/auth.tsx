import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import {
  api,
  clearStoredToken,
  getStoredToken,
  setStoredToken,
  type AuthUserProfile,
} from "./api";

interface AuthContextValue {
  user: AuthUserProfile | null;
  loading: boolean;
  bootstrapRequired: boolean;
  supportedRoles: string[];
  refreshAuth: () => Promise<void>;
  signInWithToken: (token: string, userProfile: AuthUserProfile) => void;
  signOut: () => Promise<void>;
  hasPermission: (perm: string) => boolean;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUserProfile | null>(null);
  const [loading, setLoading] = useState(true);
  const [bootstrapRequired, setBootstrapRequired] = useState(false);
  const [supportedRoles, setSupportedRoles] = useState<string[]>([]);

  const refreshAuth = useCallback(async () => {
    setLoading(true);
    try {
      const st = await api.authStatus();
      setBootstrapRequired(st.bootstrap_required);
      setSupportedRoles(st.supported_roles);
      if (getStoredToken()) {
        const me = await api.authMe();
        setUser(me);
      } else {
        setUser(null);
      }
    } catch {
      clearStoredToken();
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refreshAuth();
    const onExpired = () => {
      setUser(null);
    };
    window.addEventListener("pt-auth-expired", onExpired);
    return () => window.removeEventListener("pt-auth-expired", onExpired);
  }, [refreshAuth]);

  const signInWithToken = (token: string, userProfile: AuthUserProfile) => {
    setStoredToken(token);
    setBootstrapRequired(false);
    setUser(userProfile);
  };

  const signOut = async () => {
    try {
      if (getStoredToken()) await api.authLogout();
    } finally {
      clearStoredToken();
      setUser(null);
    }
  };

  const hasPermission = (perm: string) => {
    if (!user) return false;
    return user.permissions.includes("*") || user.permissions.includes(perm);
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        bootstrapRequired,
        supportedRoles,
        refreshAuth,
        signInWithToken,
        signOut,
        hasPermission,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
