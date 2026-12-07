import AppShell from "@/components/app/AppShell";
import DashboardProvider from "@/components/app/DashboardProvider";

export default function LearnLayout({ children }: { children: React.ReactNode }) {
  return (
    <DashboardProvider>
      <AppShell>{children}</AppShell>
    </DashboardProvider>
  );
}
