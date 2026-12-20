import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Component, Suspense, lazy, useState, type ReactNode } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";

import { ErrorBanner } from "./design-system/ErrorBanner";
import { SkeletonBlock } from "./design-system/Skeleton";
import { AppShell } from "./features/auth/components/AppShell";
import { useMe } from "./features/auth/hooks";
import { LoginPage } from "./features/auth/pages/LoginPage";
import { t } from "./i18n";

const AppointmentsPage = lazy(() =>
  import("./features/appointments/pages/AppointmentsPage").then((m) => ({
    default: m.AppointmentsPage,
  })),
);
const ScheduleSettingsPage = lazy(() =>
  import("./features/appointments/pages/ScheduleSettingsPage").then((m) => ({
    default: m.ScheduleSettingsPage,
  })),
);

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: 1, staleTime: 10_000 } },
});

class RouteErrorBoundary extends Component<
  { children: ReactNode },
  { hasError: boolean; error: unknown }
> {
  state = { hasError: false, error: null as unknown };

  static getDerivedStateFromError(error: unknown) {
    return { hasError: true, error };
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="page">
          <ErrorBanner
            error={this.state.error}
            onRetry={() => this.setState({ hasError: false, error: null })}
          />
        </div>
      );
    }
    return this.props.children;
  }
}

export function AppRoutes() {
  const me = useMe();
  const [selectedBranchId, setSelectedBranchId] = useState<number>(0);

  if (me.isLoading) {
    return (
      <div className="page">
        <SkeletonBlock height={48} />
        <SkeletonBlock height={300} />
      </div>
    );
  }

  if (me.isError) {
    return (
      <div className="page">
        <ErrorBanner error={me.error} onRetry={() => void me.refetch()} />
      </div>
    );
  }

  const user = me.data;
  if (!user) {
    return (
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="*" element={<Navigate to="/login" replace />} />
      </Routes>
    );
  }

  const activeBranchId =
    user.branches.find((b) => b.id === selectedBranchId)?.id ?? user.branches[0]?.id ?? 0;

  return (
    <AppShell user={user} branchId={activeBranchId} onBranchChange={setSelectedBranchId}>
      <RouteErrorBoundary>
        <Suspense
          fallback={
            <div className="page">
              <SkeletonBlock height={280} />
            </div>
          }
        >
          <Routes>
            <Route
              path="/appointments"
              element={<AppointmentsPage user={user} branchId={activeBranchId} />}
            />
            <Route
              path="/settings/schedule"
              element={<ScheduleSettingsPage user={user} branchId={activeBranchId} />}
            />
            <Route path="*" element={<Navigate to="/appointments" replace />} />
          </Routes>
        </Suspense>
      </RouteErrorBoundary>
    </AppShell>
  );
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <div dir="rtl" aria-label={t("appName")}>
          <AppRoutes />
        </div>
      </BrowserRouter>
    </QueryClientProvider>
  );
}
