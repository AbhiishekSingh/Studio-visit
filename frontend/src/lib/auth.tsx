import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, onSessionEnded, post, refreshSession, setAccessToken } from "../api/client";
import type { Me } from "../api/types";

type AuthState = {
  me: Me | null;
  ready: boolean;
  notice: string;
  login: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  reload: () => Promise<void>;
  can: (perm: string) => boolean;
};

const Ctx = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [ready, setReady] = useState(false);
  const [notice, setNotice] = useState("");

  const loadMe = useCallback(async () => {
    setMe(await api<Me>("/auth/me"));
  }, []);

  useEffect(() => {
    onSessionEnded((_reason, message) => {
      setMe(null);
      setNotice(message);
    });
    // On page load, a still-valid refresh cookie signs the user back in without a password.
    (async () => {
      try {
        if (await refreshSession()) await loadMe();
      } catch {
        /* stay signed out */
      } finally {
        setReady(true);
      }
    })();
  }, [loadMe]);

  const login = useCallback(async (email: string, password: string) => {
    const r = await post<{ access_token: string }>("/auth/login", { email, password });
    setAccessToken(r.access_token);
    setNotice("");
    await loadMe();
  }, [loadMe]);

  const logout = useCallback(async () => {
    try {
      await post("/auth/logout");
    } finally {
      setAccessToken(null);
      setMe(null);
    }
  }, []);

  const can = useCallback((perm: string) => !!me && me.permissions.includes(perm), [me]);

  return <Ctx.Provider value={{ me, ready, notice, login, logout, reload: loadMe, can }}>{children}</Ctx.Provider>;
}

export function useAuth(): AuthState {
  const v = useContext(Ctx);
  if (!v) throw new Error("useAuth outside AuthProvider");
  return v;
}
