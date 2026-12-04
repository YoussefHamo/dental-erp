import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createBrowserRouter, RouterProvider, type RouteObject } from "react-router-dom";

import { LoginPage } from "./features/auth/pages/LoginPage";
import { AppShell } from "./features/shell/components/AppShell";
import { NewPatientPage } from "./features/patients/pages/NewPatientPage";
import { PatientFilePage } from "./features/patients/pages/PatientFilePage";
import { PatientSearchPage } from "./features/patients/pages/PatientSearchPage";
import { BookingPage } from "./features/appointments/pages/BookingPage";
import { HomePage } from "./pages/HomePage";

export const routes: RouteObject[] = [
  { path: "/login", element: <LoginPage /> },
  { path: "/", element: <AppShell />, children: [
      { index: true, element: <HomePage /> },
      { path: "appointments", element: <BookingPage /> },
      { path: "patients", element: <PatientSearchPage /> },
      { path: "patients/new", element: <NewPatientPage /> },
      { path: "patients/:id", element: <PatientFilePage /> },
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
