import { z } from "zod";

import { t } from "../../i18n";

/** Mirrors LoginInSerializer: identifier <= 254, password <= 128, both required. */
export const loginSchema = z.object({
  identifier: z.string().trim().min(1, t("login.error.required")).max(254),
  password: z.string().min(1, t("login.error.required")).max(128),
});

export type LoginValues = z.infer<typeof loginSchema>;
