import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";

import { AppointmentsPage } from "../features/appointments/pages/AppointmentsPage";
import type { DaySchedule } from "../features/appointments/types";
import type { UserInfo } from "../features/auth/types";
import { server } from "./server";

const mockUser: UserInfo = {
  id: 1,
  employee_id: "EMP-1042",
  username: "recep_mi",
  full_name: "استقبال ميامي (DEMO)",
  role: "reception",
  permissions: [
    "appointments.view",
    "appointments.book",
    "appointments.manage_status",
    "patients.view",
    "patients.create",
  ],
  branches: [{ id: 1, code: "MI", name_ar: "ميامي", name_en: "Miami" }],
};

function makeSchedule(): DaySchedule {
  return {
    branch: { id: 1, code: "MI", name_ar: "ميامي" },
    date: "2026-12-23",
    branch_hours: { weekday: 2, is_closed: false, open_time: "09:00:00", close_time: "14:00:00" },
    clinics: [{ id: 10, name: "عيادة 1", display_order: 1, is_active: true }],
    doctors: [
      {
        id: 2,
        employee_id: "EMP-4001",
        full_name: "د. كريم (DEMO)",
        schedule: {
          id: 5,
          doctor: 2,
          doctor_name: "د. كريم (DEMO)",
          weekday: 2,
          clinic: 10,
          clinic_name: "عيادة 1",
          start_time: "10:00:00",
          end_time: "14:00:00",
          break_start: null,
          break_end: null,
        },
      },
    ],
    appointments: [
      {
        id: 99,
        branch: 1,
        patient: 7,
        patient_name: "أحمد علي (DEMO)",
        patient_file_number: "MI-00001",
        patient_phone: "+201001111111",
        doctor: 2,
        doctor_name: "د. كريم (DEMO)",
        clinic: 10,
        clinic_name: "عيادة 1",
        starts_at: "2026-12-23T08:00:00Z", // 10:00 Cairo
        ends_at: "2026-12-23T08:30:00Z",
        duration_minutes: 30,
        status: "booked",
        status_label: "محجوز",
        notes: "",
        postponed_to: null,
      },
    ],
    waitlist: [
      {
        id: 50,
        position: 1,
        patient: 8,
        patient_name: "فاطمة سالم (DEMO)",
        patient_file_number: "MI-00002",
        patient_phone: "+201002222222",
        doctor: 2,
        doctor_name: "د. كريم (DEMO)",
        wait_date: "2026-12-23",
        duration_minutes: 30,
        notes: "",
        created_at: "2026-12-23T07:00:00Z",
      },
    ],
    freed_slots_count: 1,
  };
}

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <div dir="rtl">
        <AppointmentsPage user={mockUser} branchId={1} />
      </div>
    </QueryClientProvider>,
  );
}

describe("AppointmentsPage RTL workflow", () => {
  it("renders doctor/clinic toggle, appointment card, waitlist badge, and status change", async () => {
    let statusCalled = "";
    server.use(
      http.get("/api/v1/auth/csrf/", () => HttpResponse.json({ csrfToken: "tok" })),
      http.get("/api/v1/appointments/day/", () => HttpResponse.json(makeSchedule())),
      http.post("/api/v1/appointments/99/status/", async ({ request }) => {
        const body = (await request.json()) as { status: string };
        statusCalled = body.status;
        const sc = makeSchedule();
        const a = sc.appointments[0];
        if (!a) return HttpResponse.json({}, { status: 404 });
        return HttpResponse.json({ ...a, status: body.status });
      }),
    );

    renderPage();
    expect(await screen.findByText("أحمد علي (DEMO)")).toBeInTheDocument();
    expect(screen.getByText("1 مواعيد فرغت")).toBeInTheDocument();
    expect(screen.getByText("فاطمة سالم (DEMO)")).toBeInTheDocument();

    // Switch to Clinic columns
    await userEvent.click(screen.getByRole("button", { name: "حسب العيادة" }));
    expect(screen.getByText("عيادة 1")).toBeInTheDocument();

    // Open appointment drawer and change status to confirmed
    await userEvent.click(screen.getByText("أحمد علي (DEMO)"));
    expect(await screen.findByRole("dialog", { name: "تفاصيل الموعد" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "مؤكد" }));
    await waitFor(() => expect(statusCalled).toBe("confirmed"));
  });

  it("shows error banner with trace_id and retry when day schedule fails", async () => {
    server.use(
      http.get("/api/v1/appointments/day/", () =>
        HttpResponse.json(
          { error: { code: "internal_error", message: "تعذر تحميل الجدول", field_errors: {}, trace_id: "err-42" } },
          { status: 500 },
        ),
      ),
    );
    renderPage();
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("تعذر تحميل الجدول");
    expect(alert).toHaveTextContent("err-42");
    expect(screen.getByRole("button", { name: "إعادة المحاولة" })).toBeInTheDocument();
  });

  it("supports inline quick-create patient and booking submission", async () => {
    let createdBooking = false;
    server.use(
      http.get("/api/v1/auth/csrf/", () => HttpResponse.json({ csrfToken: "tok" })),
      http.get("/api/v1/appointments/day/", () => HttpResponse.json(makeSchedule())),
      http.get("/api/v1/patients/", () => HttpResponse.json({ results: [] })),
      http.post("/api/v1/patients/", () =>
        HttpResponse.json(
          {
            id: 77,
            branch: 1,
            branch_code: "MI",
            file_number: "MI-00077",
            full_name: "يوسف محمد (DEMO)",
            phone: "+201009999999",
            notes: "",
          },
          { status: 201 },
        ),
      ),
      http.post("/api/v1/appointments/", () => {
        createdBooking = true;
        return HttpResponse.json(makeSchedule().appointments[0], { status: 201 });
      }),
    );

    renderPage();
    await screen.findByText("أحمد علي (DEMO)");
    await userEvent.click(screen.getByRole("button", { name: "حجز موعد جديد" }));
    await userEvent.click(await screen.findByRole("button", { name: "+ مريض جديد" }));
    await userEvent.type(screen.getByLabelText("اسم المريض"), "يوسف محمد (DEMO)");
    await userEvent.type(screen.getByLabelText("رقم الموبايل المصري"), "01009999999");
    await userEvent.click(screen.getByRole("button", { name: "حفظ المريض واختياره" }));

    expect(await screen.findByText("يوسف محمد (DEMO)")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "تأكيد الحجز" }));
    await waitFor(() => expect(createdBooking).toBe(true));
  });
});
