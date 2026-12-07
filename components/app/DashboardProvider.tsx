"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import { apiFetch, type Dashboard } from "@/lib/api";

interface DashboardValue {
  dashboard: Dashboard | null;
  loading: boolean;
  failed: boolean;
  reload: () => void;
}

const DashboardContext = createContext<DashboardValue | null>(null);

/** Busca `/me/dashboard` uma vez e compartilha entre o shell e a home. */
export default function DashboardProvider({ children }: { children: ReactNode }) {
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [nonce, setNonce] = useState(0);

  const reload = useCallback(() => setNonce((value) => value + 1), []);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setFailed(false);
    apiFetch<Dashboard>("/me/dashboard")
      .then((data) => {
        if (active) setDashboard(data);
      })
      .catch(() => {
        if (active) setFailed(true);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [nonce]);

  const value = useMemo(
    () => ({ dashboard, loading, failed, reload }),
    [dashboard, loading, failed, reload],
  );

  return (
    <DashboardContext.Provider value={value}>{children}</DashboardContext.Provider>
  );
}

export function useDashboard(): DashboardValue {
  const context = useContext(DashboardContext);
  if (!context) throw new Error("useDashboard precisa estar dentro de DashboardProvider.");
  return context;
}
