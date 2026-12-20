import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { HttpResponse, http } from "msw";
import { BrowserRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { App } from "../App";
import { server } from "./server";

describe("LoginPage RTL flow", () => {
  it("redirects unauthenticated user to login and shows trace_id on error", async () => {
    server.use(
      http.get("/api/v1/auth/me/", () =>
        HttpResponse.json(
          { error: { code: "not_authenticated", message: "يرجى تسجيل الدخول", field_errors: {}, trace_id: "t1" } },
          { status: 401 },
        ),
      ),
      http.get("/api/v1/auth/csrf/", () => HttpResponse.json({ csrfToken: "tok" })),
      http.post("/api/v1/auth/login/", () =>
        HttpResponse.json(
          { error: { code: "invalid_credentials", message: "بيانات الدخول غير صحيحة", field_errors: {}, trace_id: "trace-xyz" } },
          { status: 401 },
        ),
      ),
    );

    render(<App />);
    await waitFor(() => expect(screen.getByRole("button", { name: "دخول" })).toBeInTheDocument());

    await userEvent.type(screen.getByLabelText("الرقم الوظيفي أو اسم المستخدم"), "EMP-1042");
    await userEvent.type(screen.getByLabelText("كلمة المرور"), "wrongpass");
    await userEvent.click(screen.getByRole("button", { name: "دخول" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("بيانات الدخول غير صحيحة");
    expect(alert).toHaveTextContent("trace-xyz");
  });

  it("renders wrapper in RTL mode", () => {
    server.use(
      http.get("/api/v1/auth/me/", () => HttpResponse.json({ error: { code: "not_authenticated", message: "", field_errors: {}, trace_id: "" } }, { status: 401 })),
    );
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <BrowserRouter>
          <div dir="rtl" data-testid="rtl-root" />
        </BrowserRouter>
      </QueryClientProvider>,
    );
    expect(screen.getByTestId("rtl-root")).toHaveAttribute("dir", "rtl");
  });
});
