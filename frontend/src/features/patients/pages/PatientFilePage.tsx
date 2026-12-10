import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";

import { Icon } from "../../../design-system/Icon";
import { t, type MessageKey } from "../../../i18n";
import { ApiError } from "../../../lib/http";
import { useMe } from "../../auth/hooks";
import { AppointmentsTab } from "../components/AppointmentsTab";
import { MoneyTab } from "../components/MoneyTab";
import { ChartTab } from "../../chart/components/ChartTab";
import { PlanTab } from "../../chart/components/PlanTab";
import { DemographicsTab } from "../components/DemographicsTab";
import { MedicalTab } from "../components/MedicalTab";
import { NotesTab } from "../components/NotesTab";
import { PatientBanner } from "../components/PatientBanner";
import { AuditTab } from "../components/AuditTab";
import { ApprovalsTab } from "../components/ApprovalsTab";
import { PrescriptionTab } from "../components/PrescriptionTab";
import { XrayTab } from "../components/XrayTab";
import { usePatient } from "../hooks";

type TabId = "overview" | "medical" | "plan" | "chart" | "xray" | "rx" | "appts" | "money" | "approvals" | "notes" | "audit";

/** The approved 11 tabs, in the prototype's order. Five carry data: overview, medical, notes, appointments and invoices. */
const TABS: { id: TabId; label: MessageKey; icon: string }[] = [
  { id: "overview", label: "patients.tab.overview", icon: "user" },
  { id: "medical", label: "patients.tab.medical", icon: "history" },
  { id: "plan", label: "patients.tab.plan", icon: "file" },
  { id: "chart", label: "patients.tab.chart", icon: "tooth" },
  { id: "xray", label: "patients.tab.xray", icon: "xray" },
  { id: "rx", label: "patients.tab.rx", icon: "pill" },
  { id: "appts", label: "patients.tab.appts", icon: "calendar" },
  { id: "money", label: "patients.tab.money", icon: "receipt" },
  { id: "approvals", label: "patients.tab.approvals", icon: "shield" },
  { id: "notes", label: "patients.tab.notes", icon: "file" },
  { id: "audit", label: "patients.tab.audit", icon: "history" },
];

export function PatientFilePage() {
  const id = Number(useParams().id);
  const patient = usePatient(id);
  const me = useMe().data;
  // The calendar opens the chart for one visit: ?tab=chart&appointment=<id>. The patient-file
  // path keeps its own default and charts without a visit, which is the walk-in case.
  const [params] = useSearchParams();
  const [tab, setTab] = useState<TabId>((params.get("tab") as TabId) ?? "overview");
  const visit = Number(params.get("appointment")) || undefined;
  const canWrite = me?.permissions.includes("patients.write") ?? false;
  // The clinical documents (x-rays, prescriptions, consents) are the medical file's writes.
  const canMedical = me?.permissions.includes("patients.medical") ?? false;

  if (Number.isNaN(id)) return <p role="alert" className="pt-pad">{t("patients.not_found")}</p>;
  if (patient.isPending) return <div className="page" role="status">{t("common.loading")}</div>;
  if (patient.isError) {
    const missing = patient.error instanceof ApiError && patient.error.status === 404;
    return (
      <div className="pt-pad" role="alert">
        <p>{missing ? t("patients.not_found") : t("patients.error")}</p>
        <Link to="/patients">{t("patients.crumb")}</Link>
      </div>
    );
  }
  const p = patient.data;
  const active = TABS.find((x) => x.id === tab) ?? TABS[0]!;

  return (
    <>
      <div className="crumb">
        <Link to="/patients">{t("patients.crumb")}</Link>
        <Icon name="chevron" className="flip-rtl" />
        <span>{t("patients.file")}</span>
      </div>
      <PatientBanner patient={p} />
      <section className="pt-card">
        <div className="tabs" role="tablist" aria-label={t("patients.tabs")}>
          {TABS.map((x) => (
            <button
              key={x.id}
              className="tab"
              role="tab"
              type="button"
              id={`tab-${x.id}`}
              aria-selected={tab === x.id}
              aria-controls="pt-panel"
              onClick={() => setTab(x.id)}
            >
              {t(x.label)}
            </button>
          ))}
        </div>
        <div id="pt-panel" role="tabpanel" aria-labelledby={`tab-${active.id}`} className="pt-panel">
          {tab === "overview" && <DemographicsTab patient={p} canWrite={canWrite} />}
          {tab === "medical" && <MedicalTab patient={p} canWrite={canWrite} />}
          {tab === "chart" && <ChartTab patient={p} appointment={visit} />}
          {tab === "plan" && <PlanTab patient={p} />}
          {tab === "notes" && <NotesTab patient={p} canWrite={canWrite} />}
          {tab === "appts" && <AppointmentsTab patient={p} />}
          {tab === "money" && <MoneyTab patient={p} />}
          {tab === "xray" && <XrayTab patient={p.id} canWrite={canMedical} />}
          {tab === "rx" && <PrescriptionTab patient={p.id} canWrite={canMedical} />}
          {tab === "approvals" && <ApprovalsTab patient={p.id} />}
          {tab === "audit" && <AuditTab patient={p.id} patientName={p.full_name} />}
        </div>
      </section>
    </>
  );
}
