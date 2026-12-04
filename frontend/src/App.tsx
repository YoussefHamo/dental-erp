import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createBrowserRouter, RouterProvider, type RouteObject } from "react-router-dom";

import { LoginPage } from "./features/auth/pages/LoginPage";
import { AppShell } from "./features/shell/components/AppShell";
import { HomePage } from "./pages/HomePage";

export const routes: RouteObject[] = [
  { path: "/login", element: <LoginPage /> },
  { path: "/", element: <AppShell />, children: [{ index: true, element: <HomePage /> }] },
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
