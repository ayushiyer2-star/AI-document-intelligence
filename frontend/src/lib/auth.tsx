"use client";

import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import type Keycloak from "keycloak-js";
import { api, setTokenProvider, type Me } from "@/lib/api";

const AUTH_ENABLED = process.env.NEXT_PUBLIC_AUTH_ENABLED === "true";

interface AuthState {
  ready: boolean;
  me: Me | null;
  can: (permission: string) => boolean;
  logout: () => void;
}

const AuthContext = createContext<AuthState>({ ready: false, me: null, can: () => false, logout: () => {} });

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [ready, setReady] = useState(!AUTH_ENABLED);
  const [me, setMe] = useState<Me | null>(null);
  const kcRef = useRef<Keycloak | null>(null);

  useEffect(() => {
    let cancelled = false;
    async function init() {
      if (AUTH_ENABLED) {
        const { default: KeycloakCtor } = await import("keycloak-js");
        const kc = new KeycloakCtor({
          url: process.env.NEXT_PUBLIC_KEYCLOAK_URL ?? "http://localhost:8080",
          realm: process.env.NEXT_PUBLIC_KEYCLOAK_REALM ?? "docintel",
          clientId: process.env.NEXT_PUBLIC_KEYCLOAK_CLIENT_ID ?? "docintel-frontend",
        });
        await kc.init({ onLoad: "login-required", pkceMethod: "S256", checkLoginIframe: false });
        kcRef.current = kc;
        setTokenProvider(async () => {
          try {
            await kc.updateToken(30);
          } catch {
            kc.login();
          }
          return kc.token;
        });
      }
      try {
        const profile = await api<Me>("/api/me");
        if (!cancelled) setMe(profile);
      } catch {
        /* API offline — UI still renders */
      }
      if (!cancelled) setReady(true);
    }
    init();
    return () => {
      cancelled = true;
    };
  }, []);

  const can = useCallback((p: string) => !!me?.permissions.includes(p), [me]);
  const logout = useCallback(() => kcRef.current?.logout({ redirectUri: window.location.origin }), []);

  return <AuthContext.Provider value={{ ready, me, can, logout }}>{children}</AuthContext.Provider>;
}

export const useAuth = () => useContext(AuthContext);
export const authEnabled = AUTH_ENABLED;
