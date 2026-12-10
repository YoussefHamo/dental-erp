import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import type { Patient } from "../features/patients/types";
import { ar } from "../i18n/ar";
import { renderApp } from "./render";
import { http, HttpResponse, receptionMe, server } from "./server";

const patient: Patient = {
  id: 7, file_number: "MI-000007", full_name: "نورهان سيد عبد الحميد", branch: { id: 1, code: "MI" },
  phone: "+201002748815", phone_raw: "0100 274 8815", phone2: "", phone2_raw: "", age: 34, gender: "female",
  national_id: null, birth_date: "1992-11-02", has_medical_alerts: false, can_read_medical: true, address: "", source: "", family_of: null,
  payer_type: "cash", company: null, medical_card_number: "", coverage_percent: "100.00", company_name: null,
  allergies: "", chronic_conditions: "", current_medication: "", is_pregnant: null, is_smoker: false,
  medical_notes: "", notes: "", created_at: "2026-12-04T07:00:00Z", updated_at: "2026-12-04T07:00:00Z",
};

const me = {
  ...receptionMe,
  role: { code: "doctor", name_ar: "دكتور", name_en: "Doctor", all_branches: false },
  permissions: ["patients.read", "patients.write", "patients.medical", "branches.read"],
};

const page = <T,>(results: T[]) => ({ results, next: null, previous: null });

const base = [
  http.get("/api/v1/auth/me/", () => HttpResponse.json(me)),
  http.get("/api/v1/patients/7/", () => HttpResponse.json(patient)),
  http.get("/api/v1/patients/7/balance/", () => HttpResponse.json({ balance: "0.00" })),
];

async function openTab(key: string) {
  renderApp("/patients/7");
  await userEvent.click(await screen.findByRole("tab", { name: ar[key as keyof typeof ar] }));
}

describe("the medical file's clinical documents", () => {
  it("lists the x-rays and opens one through the authenticated endpoint", async () => {
    server.use(
      ...base,
      http.get("/api/v1/patients/7/xrays/", () =>
        HttpResponse.json(
          page([
            {
              id: 5, name: "بانوراما.jpg", mime_type: "image/jpeg", size_bytes: 204800,
              taken_on: "2026-12-01", note: "", uploaded_by: "د. أحمد سمير",
              uploaded_at: "2026-12-02T09:00:00Z",
            },
          ]),
        ),
      ),
    );
    await openTab("patients.tab.xray");
    const link = await screen.findByRole("link", { name: "بانوراما.jpg" });
    expect(link).toHaveAttribute("href", "/api/v1/patients/7/xrays/5/file/");
    expect(screen.getByText("د. أحمد سمير")).toBeInTheDocument();
  });

  it("says why a refused upload was refused", async () => {
    server.use(
      ...base,
      http.get("/api/v1/patients/7/xrays/", () => HttpResponse.json(page([]))),
      http.post("/api/v1/patients/7/xrays/", () =>
        HttpResponse.json(
          { error: { code: "unsupported_file_type", message: "Unsupported file type." } },
          { status: 400 },
        ),
      ),
    );
    await openTab("patients.tab.xray");
    const input = await screen.findByLabelText(ar["patients.xray.upload"]);
    await userEvent.upload(input, new File(["PK"], "scan.png", { type: "image/png" }));
    expect(await screen.findByText(ar["patients.xray.err.type"])).toBeInTheDocument();
  });

  it("writes a prescription with its drugs", async () => {
    let sent: unknown;
    server.use(
      ...base,
      http.get("/api/v1/patients/7/prescriptions/", () => HttpResponse.json(page([]))),
      http.post("/api/v1/patients/7/prescriptions/", async ({ request }) => {
        sent = await request.json();
        return HttpResponse.json(
          {
            id: 3, patient: 7, patient_name: patient.full_name, file_number: "MI-000007",
            issued_on: "2026-12-04", doctor: "د. أحمد سمير", notes: "",
            drugs: [{ name: "أوجمنتين", dose: "1 جم", frequency: "كل 12 ساعة", duration: "5 أيام", instructions: "" }],
          },
          { status: 201 },
        );
      }),
    );
    await openTab("patients.tab.rx");
    await userEvent.click(await screen.findByRole("button", { name: ar["patients.rx.new"] }));
    const panel = await screen.findByRole("dialog", { name: ar["patients.rx.new"] });
    await userEvent.type(within(panel).getByLabelText(ar["patients.rx.drug"]), "أوجمنتين");
    await userEvent.type(within(panel).getByLabelText(ar["patients.rx.dose"]), "1 جم");
    await userEvent.click(within(panel).getByRole("button", { name: ar["patients.rx.save"] }));
    await waitFor(() => expect(sent).toMatchObject({ issued_on: expect.any(String) }));
    expect((sent as { drugs: { name: string }[] }).drugs[0]?.name).toBe("أوجمنتين");
  });

  it("prints a prescription on the A4 sheet", async () => {
    server.use(
      ...base,
      http.get("/api/v1/patients/7/prescriptions/", () =>
        HttpResponse.json(
          page([
            {
              id: 3, patient: 7, patient_name: patient.full_name, file_number: "MI-000007",
              issued_on: "2026-12-04", doctor: "د. أحمد سمير", notes: "بعد الأكل",
              drugs: [{ name: "بروفين", dose: "400 مجم", frequency: "عند اللزوم", duration: "3 أيام", instructions: "" }],
            },
          ]),
        ),
      ),
    );
    await openTab("patients.tab.rx");
    await userEvent.click(await screen.findByRole("button", { name: ar["patients.rx.print"] }));
    const sheet = await screen.findByRole("document", { name: ar["print.clinic"] });
    expect(within(sheet).getByText(ar["print.clinic"])).toBeInTheDocument();
    expect(within(sheet).getByText("بروفين")).toBeInTheDocument();
  });

  it("shows the company's approvals per procedure with the split the row adds up to", async () => {
    // 800.00 priced, the company approves 500.00, the patient carries 300.00 (Youssef, 8 Dec).
    server.use(
      ...base,
      http.get("/api/v1/approvals/", () =>
        HttpResponse.json([
          {
            id: 9, entry: 31, patient: 7, patient_name: "مروة عبد الرحمن",
            tooth: "26", procedure: "حشو ضرس", company: { id: 2, name: "أكسا" },
            coverage_percent: "62.5", medical_card_number: "NC-2026-0099", status: "approved",
            requested_amount: "500.00", approved_percent: "62.5", approved_amount: "500.00",
            company_amount: "500.00",
            total_amount: "800.00", total_overridden: false, patient_amount: "300.00",
            reason: "", reversed_after_sent: false, sent_at: "2026-12-04T09:00:00Z",
            decided_at: "2026-12-04T11:30:00Z", decided_by: null, reask_reason: "",
            previous_rejection: null,
          },
        ]),
      ),
    );
    await openTab("patients.tab.approvals");
    const row = (await screen.findByText("حشو ضرس")).closest("tr");
    expect(row).not.toBeNull();
    const cells = within(row as HTMLElement);
    expect(cells.getByText("26")).toBeInTheDocument();
    expect(cells.getByText("أكسا")).toBeInTheDocument();
    expect(cells.getByText("800.00")).toBeInTheDocument();
    expect(cells.getByText("500.00")).toBeInTheDocument();
    expect(cells.getByText("300.00")).toBeInTheDocument();
    expect(cells.getByText(ar["approvals.status.approved"])).toBeInTheDocument();
  });
  it("keeps the row adding up before the company has answered", async () => {
    // A pending row carries no approved figure. A dash beside the full price read as
    // price = nothing + everything, so the row shows what was asked for and what is left of the
    // price after it (reviewer, 8 Dec).
    server.use(
      ...base,
      http.get("/api/v1/approvals/", () =>
        HttpResponse.json([
          {
            id: 12, entry: 34, patient: 7, patient_name: "مروة عبد الرحمن",
            tooth: "36", procedure: "حشو ضرس", company: { id: 2, name: "أكسا" },
            coverage_percent: "62.5", medical_card_number: "NC-2026-0099", status: "requested",
            requested_amount: "500.00", approved_percent: null, approved_amount: null,
            company_amount: "0.00",
            total_amount: "800.00", total_overridden: false, patient_amount: "800.00",
            reason: "", reversed_after_sent: false, sent_at: "2026-12-04T09:00:00Z",
            decided_at: null, decided_by: null, reask_reason: "",
            previous_rejection: null,
          },
        ]),
      ),
    );
    await openTab("patients.tab.approvals");
    const row = (await screen.findByText("حشو ضرس")).closest("tr");
    const cells = within(row as HTMLElement);
    expect(cells.getByText("800.00")).toBeInTheDocument();
    expect(cells.getByText("500.00")).toBeInTheDocument();
    expect(cells.getByText("300.00")).toBeInTheDocument();
    expect(cells.queryByText("—")).not.toBeInTheDocument();
    expect(cells.getByText(ar["approvals.status.requested"])).toBeInTheDocument();
  });
  it("puts nothing on the company and the full price on the patient when it is rejected", async () => {
    // The reviewer's point: flip the rejected branch to hand the patient the company's share and
    // the suite stayed green, so the arithmetic was assumed rather than tested. A rejected
    // procedure pays nothing, and the patient carries the price.
    server.use(
      ...base,
      http.get("/api/v1/approvals/", () =>
        HttpResponse.json([
          {
            id: 14, entry: 36, patient: 7, patient_name: "مروة عبد الرحمن",
            tooth: "46", procedure: "حشو ضرس", company: { id: 2, name: "أكسا" },
            coverage_percent: "62.5", medical_card_number: "NC-2026-0099", status: "rejected",
            requested_amount: "500.00", approved_percent: null, approved_amount: null,
            company_amount: "0.00",
            total_amount: "800.00", total_overridden: false, patient_amount: "800.00",
            reason: "مش مغطى", reversed_after_sent: false, sent_at: "2026-12-04T09:00:00Z",
            decided_at: "2026-12-04T12:00:00Z", decided_by: null, reask_reason: "",
            previous_rejection: null,
          },
        ]),
      ),
    );
    await openTab("patients.tab.approvals");
    const row = (await screen.findByText("حشو ضرس")).closest("tr");
    const cells = within(row as HTMLElement);
    expect(cells.getByText("0.00")).toBeInTheDocument();
    // The price is on the total and on the patient, and nothing of it is the company's.
    expect(cells.getAllByText("800.00")).toHaveLength(2);
    expect(cells.queryByText("500.00")).not.toBeInTheDocument();
    expect(cells.queryByText("—")).not.toBeInTheDocument();
    expect(cells.getByText(ar["approvals.status.rejected"])).toBeInTheDocument();
  });

  it("reads a percent approval as the company's share, not as nothing", async () => {
    // MI-000013 row 15 on the live host: the reviewer answered with a percentage, so the API
    // leaves `approved_amount` null, and the row printed 0.00 approved and 0.00 patient beside a
    // 2,080.00 price. The company's share is `company_amount`, and the patient owes nothing.
    server.use(
      ...base,
      http.get("/api/v1/approvals/", () =>
        HttpResponse.json([
          {
            id: 15, entry: 40, patient: 7, patient_name: "مروة عبد الرحمن",
            tooth: "36", procedure: "حشو ضرس", company: { id: 2, name: "أكسا" },
            coverage_percent: "100.00", medical_card_number: "NC-2026-0099", status: "approved",
            requested_amount: "2,080.00", approved_percent: "100.00", approved_amount: null,
            company_amount: "2,080.00", total_amount: "2,080.00", total_overridden: false,
            patient_amount: "0.00", reason: "", reversed_after_sent: false,
            sent_at: "2026-12-04T09:00:00Z", decided_at: "2026-12-04T11:30:00Z",
            decided_by: null, reask_reason: "", previous_rejection: null,
          },
        ]),
      ),
    );
    await openTab("patients.tab.approvals");
    const row = (await screen.findByText("حشو ضرس")).closest("tr");
    const cells = within(row as HTMLElement);
    // The price twice: once as the price, once as the company's share of it.
    expect(cells.getAllByText("2,080.00")).toHaveLength(2);
    expect(cells.getByText("0.00")).toBeInTheDocument();
    expect(cells.queryByText("—")).not.toBeInTheDocument();
  });

  it("labels every audit field in Arabic and keeps a value's own order", async () => {
    server.use(
      ...base,
      http.get("/api/v1/patients/7/audit/", () =>
        HttpResponse.json(
          page([
            {
              id: 20, timestamp: "2026-12-04T10:00:00Z", actor_employee_id: "EMP-1042",
              actor_name: "د. أحمد سمير", role_at_time: "doctor", role_name: "دكتور",
              branch_code: "MI", action: "create", object_type: "patient_document",
              object_id: "12", before: null,
              after: { name: "بانوراما الفك السفلي 2026-12-01.png", size_bytes: 1842319 },
              reason: "",
            },
            {
              id: 19, timestamp: "2026-12-03T09:00:00Z", actor_employee_id: "EMP-3300",
              actor_name: "منى عبد الله", role_at_time: "reception", role_name: "استقبال",
              branch_code: "MI", action: "update", object_type: "patient", object_id: "7",
              before: { phone: "+201002748800" }, after: { phone: "+201002748815" }, reason: "",
            },
          ]),
        ),
      ),
    );
    await openTab("patients.tab.audit");
    const rows = await screen.findAllByRole("row");
    const created = within(rows[1] as HTMLElement).getAllByRole("cell").at(-1) as HTMLElement;
    // no raw API field name reaches the screen
    expect(created.textContent).not.toMatch(/size_bytes|issued_on|uploaded_at/);
    const items = created.querySelectorAll("li");
    expect(items[0]?.textContent).toBe(
      `${ar["patients.audit.field.name"]}: بانوراما الفك السفلي 2026-12-01.png`,
    );
    expect(items[1]?.textContent).toBe(`${ar["patients.audit.field.size_bytes"]}: 1842319`);
    // the phone change reads before -> after, each number isolated
    const changed = within(rows[2] as HTMLElement).getAllByRole("cell").at(-1) as HTMLElement;
    const phone = changed.querySelector("li");
    expect(phone?.textContent).toBe(
      `${ar["patients.audit.field.phone"]}: ${ar["patients.audit.from"]} +201002748800 ${ar["patients.audit.to"]} +201002748815`,
    );
  });

  it("shows the audit clock on the centre's clock in 12-hour text", async () => {
    server.use(
      ...base,
      http.get("/api/v1/patients/7/audit/", () =>
        HttpResponse.json(
          page([
            {
              id: 21, timestamp: "2026-12-04T10:00:00Z", actor_employee_id: "EMP-1042",
              actor_name: "د. أحمد سمير", role_at_time: "doctor", role_name: "دكتور",
              branch_code: "MI", action: "update", object_type: "appointment", object_id: "3",
              before: { start_time: "09:00" }, after: { start_time: "14:30" }, reason: "",
            },
          ]),
        ),
      ),
    );
    await openTab("patients.tab.audit");
    const rows = await screen.findAllByRole("row");
    // 10:00Z is noon in Cairo; the machine's ISO string never reaches the screen.
    expect(within(rows[1] as HTMLElement).getAllByRole("cell")[0]?.textContent).toBe(
      "4 ديسمبر 2026 12:00 PM",
    );
    // A stored "HH:mm" in the change list reads as the same 12-hour time the screen it came from shows.
    const changed = within(rows[1] as HTMLElement).getAllByRole("cell").at(-1) as HTMLElement;
    expect(changed.textContent).toContain("2:30 PM");
    expect(changed.textContent).not.toContain("14:30");
  });

  it.each([
    ["dicom_compressed_unsupported", "patients.xray.err.dicom_compressed"],
    ["dicom_unreadable", "patients.xray.err.dicom_unreadable"],
    ["dicom_no_pixel_data", "patients.xray.err.dicom_no_image"],
    ["dicom_image_too_large", "patients.xray.err.dicom_big"],
    ["dicom_unsupported_photometric", "patients.xray.err.dicom_colour"],
  ] as const)("shows its own Arabic line for the refusal %s", async (code, key) => {
    server.use(
      ...base,
      http.get("/api/v1/patients/7/xrays/", () => HttpResponse.json(page([]))),
      http.post("/api/v1/patients/7/xrays/", () =>
        HttpResponse.json({ error: { code, message: "x" } }, { status: 400 }),
      ),
    );
    await openTab("patients.tab.xray");
    const input = await screen.findByLabelText(ar["patients.xray.upload"]);
    await userEvent.upload(input, new File(["x"], "pano.dcm", { type: "application/dicom" }), {
      applyAccept: false,
    });
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(ar[key]);
    expect(ar[key]).not.toBe(code);
    expect(ar[key]).toMatch(/[\u0600-\u06FF]/);
  });

  it("states the upload limits as a sentence", () => {
    expect(ar["patients.xray.hint"]).toBe(
      "JPG أو PNG أو PDF بحد أقصى 15 ميجابايت للملف، أو DICOM غير مضغوط بحد أقصى 60 ميجابايت.",
    );
  });

  it("lists a DICOM with its Arabic facts, a frame count, a preview and the original", async () => {
    server.use(
      ...base,
      http.get("/api/v1/patients/7/xrays/", () =>
        HttpResponse.json(
          page([
            {
              id: 5, name: "بانوراما.jpg", mime_type: "image/jpeg", size_bytes: 204800,
              taken_on: "2026-12-01", note: "", uploaded_by: "د. أحمد سمير",
              uploaded_at: "2026-12-02T09:00:00Z", kind: "image", dicom: null,
            },
            {
              id: 6, name: "pano.dcm", mime_type: "application/dicom", size_bytes: 8_400_000,
              taken_on: null, note: "", uploaded_by: "د. أحمد سمير",
              uploaded_at: "2026-12-03T09:00:00Z", kind: "dicom",
              dicom: {
                modality: "PX", study_date: "2026-12-01", body_part: "JAW",
                device: "Acme Dental Pano 3000", number_of_frames: 3,
              },
            },
          ]),
        ),
      ),
    );
    await openTab("patients.tab.xray");
    const details = await screen.findByTestId("dicom-details");
    expect(details.textContent).toContain(ar["patients.xray.modality.PX"]);
    expect(details.textContent).toContain(ar["patients.xray.body.JAW"]);
    expect(details.textContent).toContain("2026-12-01");
    expect(details.textContent).toContain("Acme Dental Pano 3000");
    expect(screen.getByTestId("dicom-frames").textContent).toContain("3");
    expect(screen.getByRole("link", { name: ar["patients.xray.original"] })).toHaveAttribute(
      "href",
      "/api/v1/patients/7/xrays/6/original/",
    );
    await userEvent.click(screen.getByRole("button", { name: ar["patients.xray.preview"] }));
    expect(screen.getByRole("img", { name: ar["patients.xray.preview"] })).toHaveAttribute(
      "src",
      "/api/v1/patients/7/xrays/6/file/",
    );
  });

  it("keeps the x-ray table inside the card for a 160-character name", async () => {
    const hostile = `${"a".repeat(156)}.jpg`;
    server.use(
      ...base,
      http.get("/api/v1/patients/7/xrays/", () =>
        HttpResponse.json(
          page([
            {
              id: 9, name: hostile, mime_type: "image/jpeg", size_bytes: 204800,
              taken_on: "2026-12-01", note: "", uploaded_by: "د. أحمد سمير",
              uploaded_at: "2026-12-02T09:00:00Z", kind: "image", dicom: null,
            },
          ]),
        ),
      ),
    );
    await openTab("patients.tab.xray");
    const table = await screen.findByRole("table");
    // fixed layout plus a wrapping name cell: jsdom has no layout, so this pins the contract the
    // stylesheet implements (patient.css .lines--xray), and the browser shot proves the pixels.
    expect(hostile).toHaveLength(160);
    expect(table).toHaveClass("lines--xray");
    expect(within(table).getByText(hostile).closest("td")).toHaveClass("lines__name");
  });

  it("reads money as EGP, a list as a summary, and hides nothing", async () => {
    server.use(
      ...base,
      http.get("/api/v1/patients/7/audit/", () =>
        HttpResponse.json(
          page([
            {
              id: 30, timestamp: "2026-12-04T11:00:00Z", actor_employee_id: "EMP-1042",
              actor_name: "د. أحمد سمير", role_at_time: "doctor", role_name: "دكتور",
              branch_code: "MI", action: "chart.entry.price", object_type: "chart.ToothEntry",
              object_id: "5", before: { total_pt: 200000 },
              after: {
                total_pt: 250000,
                lines: [{ description: "حشو ضرس" }, { description: "تنظيف جير" }],
                coverage_percent_bp: 8000,
                phone: "+201002748815",
                phone_raw: "+201002748815",
                address: "ميامي",
              },
              reason: "",
            },
          ]),
        ),
      ),
    );
    await openTab("patients.tab.audit");
    const row = (await screen.findAllByRole("row"))[1] as HTMLElement;
    const cell = within(row).getAllByRole("cell").at(-1) as HTMLElement;
    // 250000 piasters, not a bare integer
    expect(cell.textContent).toContain("2,500.00 ج.م");
    // basis points read as a percentage
    expect(cell.textContent).toContain("80.00%");
    // a list reads as its names, never as JSON
    expect(cell.textContent).toContain("حشو ضرس، تنظيف جير");
    const auditText = cell.textContent ?? "";
    expect(auditText).not.toContain("[");
    expect(auditText).not.toContain("{");
    expect(auditText).not.toContain("total_pt");
    expect(auditText).not.toContain("coverage_percent_bp");
    // the action is Arabic, not the code
    expect(within(row).getByText(ar["patients.audit.action.entry_price"])).toBeInTheDocument();
    // four shown, the rest counted and reachable
    expect(cell.querySelectorAll("li")).toHaveLength(4);
    const more = within(cell).getByRole("button");
    expect(more.textContent).toContain("2");
    await userEvent.click(more);
    expect(cell.querySelectorAll("li")).toHaveLength(6);
  });

  it("reads codes, references and empty columns as a person would", async () => {
    server.use(
      ...base,
      http.get("/api/v1/patients/7/audit/", () =>
        HttpResponse.json(
          page([
            {
              id: 40, timestamp: "2026-12-04T12:00:00Z", actor_employee_id: "EMP-1042",
              actor_name: "د. أحمد سمير", role_at_time: "doctor", role_name: "دكتور",
              branch_code: "MI", action: "create", object_type: "patient",
              object_id: "7", before: null,
              after: {
                full_name: "نورهان سيد عبد الحميد",
                gender: "female",
                payer_type: "cash",
                status: "draft",
                mime: "image/jpeg",
                patient_id: 7,
                doctor_id: 6,
                notes: "",
                phone2: "",
                company_id: null,
              },
              reason: "",
            },
            {
              id: 39, timestamp: "2026-12-04T11:00:00Z", actor_employee_id: "EMP-1042",
              actor_name: "د. أحمد سمير", role_at_time: "doctor", role_name: "دكتور",
              branch_code: "MI", action: "update", object_type: "chart.ToothEntry",
              object_id: "5", before: { status: "planned" },
              after: { status: "status_added_later" }, reason: "",
            },
            {
              id: 38, timestamp: "2026-12-04T10:00:00Z", actor_employee_id: "EMP-1042",
              actor_name: "د. أحمد سمير", role_at_time: "doctor", role_name: "دكتور",
              branch_code: "MI", action: "update", object_type: "patient",
              object_id: "7", before: { notes: "ملاحظة قديمة" }, after: { notes: "" }, reason: "",
            },
            {
              id: 37, timestamp: "2026-12-04T09:00:00Z", actor_employee_id: "EMP-1042",
              actor_name: "منى عبد الله", role_at_time: "reception", role_name: "استقبال",
              branch_code: "MI", action: "create", object_type: "invoice",
              object_id: "1", before: null,
              after: {
                lines: [
                  { procedure: "FILL", quantity: 2, total_pt: 250000 },
                  { procedure: "CONS", quantity: 1, total_pt: 15000 },
                ],
              },
              reason: "",
            },
          ]),
        ),
      ),
    );
    await openTab("patients.tab.audit");
    const rows = await screen.findAllByRole("row");
    const created = within(rows[1] as HTMLElement).getAllByRole("cell").at(-1) as HTMLElement;
    // a code reads in Arabic, never as the stored token
    expect(created.textContent).toContain(ar["patients.audit.val.female"]);
    expect(created.textContent).toContain(ar["patients.audit.val.payer_cash"]);
    expect(created.textContent).toContain(ar["patients.audit.val.draft"]);
    // three columns carried nothing, so seven changes remain and the count says so
    const more = within(created).getByRole("button");
    expect(more.textContent).toContain("3");
    await userEvent.click(more);
    expect(created.textContent).toContain(ar["patients.audit.val.jpeg"]);
    expect(created.textContent).not.toContain("female");
    expect(created.textContent).not.toContain("image/jpeg");
    // a reference reads as the name we know, or as a number that says it is a number
    expect(created.textContent).toContain(patient.full_name);
    expect(created.textContent).toContain(`${ar["patients.audit.ref"]} 6`);
    // columns a create row left blank are not listed as changes
    expect(created.textContent).not.toContain(ar["patients.audit.field.notes"]);
    expect(created.textContent).not.toContain(ar["patients.audit.field.phone2"]);
    expect(created.textContent).not.toContain(ar["patients.audit.field.company"]);
    // a code the dictionary has not met yet still reads Arabic
    const later = within(rows[2] as HTMLElement).getAllByRole("cell").at(-1) as HTMLElement;
    expect(later.textContent).toContain(ar["patients.audit.val.unknown"]);
    expect(later.textContent).not.toContain("status_added_later");
    expect(later.textContent).toContain(ar["patients.audit.val.planned"]);
    // a field the user emptied keeps its line, and says it is empty
    const cleared = within(rows[3] as HTMLElement).getAllByRole("cell").at(-1) as HTMLElement;
    expect(cleared.textContent).toContain(ar["patients.audit.field.notes"]);
    expect(cleared.textContent).toContain("ملاحظة قديمة");
    expect(cleared.textContent).toContain(ar["patients.audit.empty_value"]);
    // a billed line reads as the procedure's name, and a code we do not know stays as it is
    const billed = within(rows[4] as HTMLElement).getAllByRole("cell").at(-1) as HTMLElement;
    expect(billed.textContent).toContain("FILL ×2");
    expect(billed.textContent).toContain(ar["patients.audit.val.cons"]);
    expect(billed.textContent).not.toContain(ar["patients.audit.val.unknown"]);
  });

  it("shows the patient audit with the entity in Arabic, newest first", async () => {
    server.use(
      ...base,
      http.get("/api/v1/patients/7/audit/", () =>
        HttpResponse.json(
          page([
            {
              id: 12, timestamp: "2026-12-04T10:00:00Z", actor_employee_id: "EMP-2001",
              actor_name: "د. أحمد سمير", role_at_time: "doctor", role_name: "دكتور", branch_code: "MI", action: "create",
              object_type: "patient_document", object_id: "5", before: null,
              after: { name: "بانوراما.jpg" }, reason: "",
            },
            {
              id: 11, timestamp: "2026-12-03T09:00:00Z", actor_employee_id: "EMP-1042",
              actor_name: "منى عبد الله", role_at_time: "reception", role_name: "استقبال", branch_code: "MI", action: "update",
              object_type: "patient", object_id: "7", before: { phone_raw: "0100" },
              after: { phone_raw: "0111" }, reason: "",
            },
          ]),
        ),
      ),
    );
    await openTab("patients.tab.audit");
    expect(await screen.findByText(ar["patients.audit.entity.document"])).toBeInTheDocument();
    expect(screen.getByText(ar["patients.audit.entity.patient"])).toBeInTheDocument();
    expect(screen.getByText(ar["patients.audit.action.create"])).toBeInTheDocument();
    const rows = screen.getAllByRole("row").slice(1);
    expect(within(rows[0] as HTMLElement).getByText(/د\. أحمد سمير/)).toBeInTheDocument();
  });
});
