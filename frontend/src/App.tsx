import { RefundQueuePage } from "./features/billing/pages/RefundQueuePage";
import { CrmPage } from "./features/crm/pages/CrmPage";
import { ApprovalsPage } from "./features/insurance/pages/ApprovalsPage";
import { UndoQueuePage } from "./features/chart/pages/UndoQueuePage";
import { NotificationsPage } from "./features/notifications/pages/NotificationsPage";
import { ClaimsPage } from "./features/insurance/pages/ClaimsPage";
import { CompaniesPage } from "./features/insurance/pages/CompaniesPage";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createBrowserRouter, RouterProvider, type RouteObject } from "react-router-dom";

import { LoginPage } from "./features/auth/pages/LoginPage";
import { AppShell } from "./features/shell/components/AppShell";
import { NewPatientPage } from "./features/patients/pages/NewPatientPage";
import { PatientFilePage } from "./features/patients/pages/PatientFilePage";
import { PatientSearchPage } from "./features/patients/pages/PatientSearchPage";
import { BookingPage } from "./features/appointments/pages/BookingPage";
import { InvoiceListPage } from "./features/billing/pages/InvoiceListPage";
import { InvoicePage } from "./features/billing/pages/InvoicePage";
import { ShiftPage } from "./features/billing/pages/ShiftPage";
import { StatementPage } from "./features/billing/pages/StatementPage";
import { ShiftReviewPage } from "./features/billing/pages/ShiftReviewPage";
import { ShiftReviewDetailPage } from "./features/billing/pages/ShiftReviewDetailPage";
import { HomePage } from "./pages/HomePage";
import { ReportsPage } from "./pages/ReportsPage";
import { PermissionsPage } from "./features/settings/pages/PermissionsPage";
import { PricesPage } from "./features/settings/pages/PricesPage";
import { BranchesPage } from "./features/settings/pages/BranchesPage";
import { AppointmentSettingsPage } from "./features/settings/pages/AppointmentSettingsPage";
import { PasswordPage } from "./features/auth/pages/PasswordPage";

export const routes: RouteObject[] = [
  { path: "/login", element: <LoginPage /> },
  { path: "/", element: <AppShell />, children: [
      { index: true, element: <HomePage /> },
      { path: "appointments", element: <BookingPage /> },
      { path: "patients", element: <PatientSearchPage /> },
      { path: "reports", element: <ReportsPage /> },
      { path: "patients/new", element: <NewPatientPage /> },
      { path: "invoices", element: <InvoiceListPage /> },
      { path: "invoices/new", element: <InvoicePage /> },
      { path: "invoices/:id", element: <InvoicePage /> },
      { path: "shift", element: <ShiftPage /> },
      { path: "shift/review", element: <ShiftReviewPage /> },
      { path: "shift/review/:id", element: <ShiftReviewDetailPage /> },
      { path: "approvals", element: <ApprovalsPage /> },
      { path: "refunds", element: <RefundQueuePage /> },
      { path: "crm", element: <CrmPage /> },
      { path: "undos", element: <UndoQueuePage /> },
      { path: "claims", element: <ClaimsPage /> },
      { path: "notifications", element: <NotificationsPage /> },
      { path: "settings/companies", element: <CompaniesPage /> },
      { path: "settings/permissions", element: <PermissionsPage /> },
      { path: "settings/prices", element: <PricesPage /> },
      { path: "settings/branches", element: <BranchesPage /> },
      { path: "settings/appointments", element: <AppointmentSettingsPage /> },
      { path: "password", element: <PasswordPage /> },
      { path: "patients/:id", element: <PatientFilePage /> },
      { path: "patients/:id/statement", element: <StatementPage /> },
    ],
  },
];

export function makeQueryClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false } } });
}

const queryClient = makeQueryClient();
const router = createBrowserRouter(routes);

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  );
}
