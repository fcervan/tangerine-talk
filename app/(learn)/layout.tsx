import type { Dashboard } from "@/lib/api";
import AppShell from "@/components/app/AppShell";
import DashboardProvider from "@/components/app/DashboardProvider";
import { cookies } from "next/headers";

const API_URL = process.env.API_INTERNAL_URL ?? "http://localhost:8010";

/**
 * Busca o painel no servidor antes do primeiro paint.
 *
 * Sem isso a home renderizava vazia e crescia quando `/me/dashboard` chegava,
 * causando layout shift (CLS) e atrasando o LCP. Uma falha aqui não derruba a
 * página: o provider tenta de novo no cliente.
 */
async function loadDashboard(): Promise<Dashboard | null> {
  const token = cookies().get("tt_access")?.value;
  if (!token) return null;
  try {
    const response = await fetch(`${API_URL}/me/dashboard`, {
      headers: { cookie: `tt_access=${token}` },
      cache: "no-store",
      signal: AbortSignal.timeout(4000),
    });
    if (!response.ok) return null;
    return (await response.json()) as Dashboard;
  } catch {
    return null;
  }
}

export default async function LearnLayout({ children }: { children: React.ReactNode }) {
  const dashboard = await loadDashboard();
  return (
    <DashboardProvider initialDashboard={dashboard}>
      <AppShell>{children}</AppShell>
    </DashboardProvider>
  );
}
