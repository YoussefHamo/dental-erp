import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

// Before anything that builds a schema: the page's policy has no 'unsafe-eval' (see the file).
import "./lib/zod-setup";

import "./styles/tokens.css";
import "./styles/base.css";
import "./styles/components.css";
import "./styles/shell.css";
import "./styles/login.css";
import "./styles/patient.css";
import "./styles/booking.css";
import "./styles/invoice.css";
import "./styles/statement.css";
import "./styles/chart.css";
import "./styles/permissions.css";
import "./styles/app.css";
import "./styles/home.css";
import "./styles/reports.css";
import "./styles/notifications.css";
import { App } from "./App";

const el = document.getElementById("root");
if (!el) throw new Error("#root missing");
createRoot(el).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
