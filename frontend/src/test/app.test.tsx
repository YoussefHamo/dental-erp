import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ar } from "../i18n/ar";
import { authError, http, HttpResponse, managerMe, receptionMe, server } from "./server";
import { renderApp } from "./render";

const signedOut = () => http.get("/api/v1/auth/me/", () => authError("not_authenticated", 401));
const signedIn = (me: typeof receptionMe) => http.get("/api/v1/auth/me/", () => HttpResponse.json(me));

describe("routing", () => {
  it("sends a signed-out visitor to the login screen", async () => {
    server.use(signedOut());
    renderApp("/");
    expect(await screen.findByRole("heading", { name: ar["login.title"] })).toBeInTheDocument();
  });
});

describe("login", () => {
  it("accepts an Arabic username with a space and trims only its edges", async () => {
    let received = "";
    server.use(signedOut(), http.post("/api/v1/auth/login/", async ({ request }) => {
      const body = await request.json() as { identifier: string };
      received = body.identifier;
      return authError("invalid_credentials", 401);
    }));
    renderApp("/login");
    await userEvent.type(await screen.findByLabelText(ar["login.identifier"]), "  يوسف خليل  ");
    await userEvent.type(screen.getByLabelText(ar["login.password"]), "synthetic-password");
    await userEvent.click(screen.getByRole("button", { name: new RegExp(ar["login.submit"]) }));
    await screen.findByRole("alert");
    expect(received).toBe("يوسف خليل");
  });

  it("shows required-field errors from the zod schema without calling the API", async () => {
    server.use(signedOut());
    renderApp("/login");
    await userEvent.click(await screen.findByRole("button", { name: new RegExp(ar["login.submit"]) }));
    expect(await screen.findAllByText(ar["login.error.required"])).toHaveLength(2);
  });

  it("shows the invalid-credentials banner with the trace id", async () => {
    server.use(signedOut(), http.post("/api/v1/auth/login/", () => authError("invalid_credentials", 401)));
    renderApp("/login");
    await userEvent.type(await screen.findByLabelText(ar["login.identifier"]), "EMP-1042");
    await userEvent.type(screen.getByLabelText(ar["login.password"]), "wrong");
    await userEvent.click(screen.getByRole("button", { name: new RegExp(ar["login.submit"]) }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(ar["login.error.invalid"]);
    expect(alert).toHaveTextContent("tr-123");
  });

  it("maps server field errors onto the field", async () => {
    server.use(signedOut(), http.post("/api/v1/auth/login/", () =>
      authError("validation_error", 400, { identifier: ["Enter a valid identifier."] })));
    renderApp("/login");
    await userEvent.type(await screen.findByLabelText(ar["login.identifier"]), "x");
    await userEvent.type(screen.getByLabelText(ar["login.password"]), "y");
    await userEvent.click(screen.getByRole("button", { name: new RegExp(ar["login.submit"]) }));
    expect(await screen.findByText("Enter a valid identifier.")).toBeInTheDocument();
  });

  it("disables submit while pending and lands in the shell on success", async () => {
    let me: typeof receptionMe | null = null;
    server.use(
      http.get("/api/v1/auth/me/", () => (me ? HttpResponse.json(me) : authError("not_authenticated", 401))),
      http.post("/api/v1/auth/login/", async () => { me = receptionMe; return HttpResponse.json(receptionMe); }),
    );
    renderApp("/login");
    await userEvent.type(await screen.findByLabelText(ar["login.identifier"]), "EMP-1042");
    await userEvent.type(screen.getByLabelText(ar["login.password"]), "pw");
    await userEvent.click(screen.getByRole("button", { name: new RegExp(ar["login.submit"]) }));
    // The home heading carries the day beside its title, so match the title, not the whole name.
    expect(await screen.findByRole("heading", { name: new RegExp(ar["home.title"]) })).toBeInTheDocument();
  });

  it("has no remember-me control (SECURITY.md)", async () => {
    server.use(signedOut());
    renderApp("/login");
    await screen.findByRole("heading", { name: ar["login.title"] });
    expect(screen.queryByRole("checkbox")).toBeNull();
  });
});

describe("shell", () => {
  it("shows only the single permitted branch for reception", async () => {
    server.use(signedIn(receptionMe));
    renderApp("/");
    const btn = await screen.findByRole("button", { name: ar["shell.branch_switch"] });
    expect(btn).toHaveTextContent("ميامي");
    expect(btn).toBeDisabled();
  });

  it("lists exactly the permitted branches for a two-branch manager", async () => {
    server.use(signedIn(managerMe));
    renderApp("/");
    await userEvent.click(await screen.findByRole("button", { name: ar["shell.branch_switch"] }));
    const options = within(screen.getByRole("listbox")).getAllByRole("option");
    expect(options.map((o) => o.textContent)).toEqual(["سموحةSM", "نادي سموحةNS"]);
    await userEvent.click(within(options[1]!).getByRole("button"));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: ar["shell.branch_switch"] })).toHaveTextContent("NS"));
  });

  it("disables unbuilt nav items instead of leaving dead links", async () => {
    server.use(signedIn(receptionMe));
    renderApp("/");
    const nav = await screen.findByRole("navigation", { name: ar["nav.main"] });
    expect(within(nav).getByText(ar["nav.patients"]).closest("[aria-disabled]")).toHaveAttribute("aria-disabled", "true");
  });

  it("hides inactive branches from the switcher", async () => {
    const me = {
      ...managerMe,
      branches: [...managerMe.branches, { ...managerMe.branches[0]!, id: 9, code: "HV", name_ar: "هانوفيل", is_active: false }],
    };
    server.use(signedIn(me));
    renderApp("/");
    await userEvent.click(await screen.findByRole("button", { name: ar["shell.branch_switch"] }));
    const codes = within(screen.getByRole("listbox")).getAllByRole("option").map((o) => o.textContent);
    expect(codes).toHaveLength(2);
    expect(codes.join("")).not.toContain("HV");
  });
});
