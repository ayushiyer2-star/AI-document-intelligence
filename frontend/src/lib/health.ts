"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";

export interface Health {
  status: "ok" | "degraded";
  checks: {
    postgres: boolean;
    qdrant: boolean;
    elasticsearch: boolean;
    redis: boolean;
    llm: { ok: boolean; provider: "anthropic"; configured: string; allowed?: string[]; display_name?: string; error?: string };
  };
  env?: "development" | "production";
  auth?: boolean;
}

export type HealthState = { state: "loading" } | { state: "offline"; error: string } | { state: "ready"; health: Health };

export function useHealth(intervalMs = 30_000): HealthState {
  const [s, setS] = useState<HealthState>({ state: "loading" });
  useEffect(() => {
    let alive = true;
    const run = () =>
      api<Health>("/api/health")
        .then((health) => alive && setS({ state: "ready", health }))
        .catch((e) => alive && setS({ state: "offline", error: (e as Error).message }));
    run();
    const t = setInterval(run, intervalMs);
    return () => {
      alive = false;
      clearInterval(t);
    };
  }, [intervalMs]);
  return s;
}
