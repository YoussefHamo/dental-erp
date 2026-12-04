import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import type { Patient } from "../features/patients/types";
import { ar } from "../i18n/ar";
import { http, HttpResponse, receptionMe, server } from "./server";
import { renderApp } from "./render";

const patient: Patient = {
  id: 7, file_number: "MI-000007", full_name: "نورهان سيد عبد الحميد", branch: { id: 1, code: "MI" },
  phone: "+201002748815", phone_raw: "0100 274 8815", phone2: "", phone2_raw: "", age: 34, gender: "female",
  national_id: null, birth_date: "1992-11-02", has_medical_alerts: false, can_read_medical: true, address: "", source: "", family_of: null,
  payer_type: "cash", company: null, medical_card_number: "", company_name: null,
  allergies: "", chronic_conditions: "", current_medication: "", is_pregnant: null, is_smoker: false,
  medical_notes: "", notes: "", created_at: "2026-12-04T07:00:00Z", updated_at: "2026-12-04T07:00:00Z",
};

const types = [
  { id: 1, code: "composite1", name_ar: "كمبوزيت كلاس 1", color: "#2563EB", sort: 0 },
  { id: 5, code: "root_canal", name_ar: "علاج عصب", color: "#D97706", sort: 4 },
];

const chart = (entries: unknown[] = []) => ({
  patient: 7, dentition: "permanent", entries, tooth_conditions: [], procedure_types: types,
});

const base = (me: object) => [
  http.get("/api/v1/auth/me/", () => HttpResponse.json(me)),
  http.get("/api/v1/patients/7/", () => HttpResponse.json(patient)),
  http.get("/api/v1/patients/7/balance/", () => HttpResponse.json({ balance: "0.00" })),
];

const doctorMe = { ...receptionMe, role: { ...receptionMe.role, code: "doctor" }, permissions: ["patients.read", "branches.read", "chart.read", "chart.write", "chart.complete"] };
const readerMe = { ...receptionMe, permissions: ["patients.read", "branches.read", "chart.read"] };

async function openChart() {
  renderApp("/patients/7");
  await userEvent.click(await screen.findByRole("tab", { name: ar["patients.tab.chart"] }));
}

describe("dental chart", () => {
  it("draws the right jaw from the crop and mirrors the left jaw in code", async () => {
    server.use(...base(doctorMe), http.get("/api/v1/patients/7/chart/", () => HttpResponse.json(chart())));
    await openChart();
    const right = await screen.findByTestId("tooth-16");
    const rightImg = right.querySelector("img")!;
    expect(rightImg.getAttribute("src")).toBe("/teeth/perm/16-side.png");
    expect(rightImg.style.transform).toBe("");
    const left = screen.getByTestId("tooth-26");
    const leftImg = left.querySelector("img")!;
    expect(leftImg.getAttribute("src")).toBe("/teeth/perm/16-side.png");
    expect(leftImg.style.transform).toBe("scaleX(-1)");
    // the lower jaw uses the lower-right crops, mirrored for the lower-left
    expect(screen.getByTestId("tooth-46").querySelector("img")!.getAttribute("src")).toBe("/teeth/perm/46-side.png");
    expect(screen.getByTestId("tooth-36").querySelector("img")!.getAttribute("src")).toBe("/teeth/perm/46-side.png");
  });

  it("records a procedure by clicking the tooth, with no form", async () => {
    let body: Record<string, unknown> | null = null;
    server.use(
      ...base(doctorMe),
      http.get("/api/v1/patients/7/chart/", () => HttpResponse.json(chart())),
      http.post("/api/v1/patients/7/chart/entries/", async ({ request }) => {
        body = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({ id: 1, dentition: "permanent", tooth: "16", procedure_type: types[0], surface: "whole", status: "planned", doctor: { id: 4, name: "د. أحمد سمير" }, note: "", created_at: "2026-12-04T10:00:00Z" }, { status: 201 });
      }),
    );
    await openChart();
    await userEvent.click(await screen.findByTestId("tooth-16"));
    await waitFor(() => expect(body).not.toBeNull());
    expect(body).toEqual({ dentition: "permanent", tooth: "16", procedure_type: 1, status: "planned" });
  });

  it("mirrors the completed fill with the tooth on the left jaw", async () => {
    const completed = (tooth: string) => ({ id: Number(tooth), dentition: "permanent", tooth, procedure_type: types[0], surface: "whole", status: "completed", doctor: { id: 4, name: "د. أحمد سمير" }, note: "", created_at: "2026-12-04T10:00:00Z" });
    server.use(...base(doctorMe), http.get("/api/v1/patients/7/chart/", () => HttpResponse.json(chart([completed("16"), completed("26")]))));
    await openChart();
    await screen.findByTestId("tooth-26");
    const fill = (id: string) => screen.getByTestId(`tooth-${id}`).querySelector(".tooth__fill") as HTMLElement;
    expect(fill("16").style.transform).toBe("");
    expect(fill("26").style.transform).toBe("scaleX(-1)");
    expect(fill("26").style.background || fill("26").style.backgroundColor).toBeTruthy();
  });

  it("offers completed only to the doctor", async () => {
    server.use(...base(doctorMe), http.get("/api/v1/patients/7/chart/", () => HttpResponse.json(chart())));
    await openChart();
    expect(await screen.findByRole("option", { name: ar["chart.status.completed"] })).toBeInTheDocument();
  });

  it("is read only without chart.write", async () => {
    server.use(...base(readerMe), http.get("/api/v1/patients/7/chart/", () => HttpResponse.json(chart())));
    await openChart();
    expect(await screen.findByText(ar["pt.chart.readonly"])).toBeInTheDocument();
    expect(screen.getByTestId("tooth-16")).toBeDisabled();
    expect(screen.queryByRole("option", { name: ar["chart.status.completed"] })).not.toBeInTheDocument();
  });

  it("denies the tab without chart.read", async () => {
    let called = false;
    server.use(
      http.get("/api/v1/auth/me/", () => HttpResponse.json({ ...receptionMe, permissions: ["patients.read", "branches.read"] })),
      http.get("/api/v1/patients/7/", () => HttpResponse.json(patient)),
      http.get("/api/v1/patients/7/balance/", () => HttpResponse.json({ balance: "0.00" })),
      http.get("/api/v1/patients/7/chart/", () => { called = true; return HttpResponse.json(chart()); }),
    );
    await openChart();
    expect(await screen.findByText(ar["pt.chart.denied"])).toBeInTheDocument();
    expect(called).toBe(false);
  });
});
