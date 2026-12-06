import { t } from "../../i18n";
import type { Branch } from "../auth/types";

/** Which places the home's figures add up: the shell's branch, or every branch the person may see.
 *  Shown only to someone for whom the wider view is a different answer - a role that sees every
 *  branch, or one with more than one of its own. A one-branch account never gets it. */
export function ScopeChoice({
  wide,
  onChange,
  current,
  seesAll,
}: {
  wide: boolean;
  onChange: (wide: boolean) => void;
  current: Branch | null;
  /** The role sees every branch (the owner); otherwise the wide view is the person's own branches. */
  seesAll: boolean;
}) {
  return (
    <div className="segmented" role="group" aria-label={t("home.scope.control")}>
      <button
        className={`segmented__item${wide ? " is-active" : ""}`}
        type="button"
        aria-pressed={wide}
        onClick={() => onChange(true)}
      >
        {seesAll ? t("home.scope.all") : t("home.scope.mine")}
      </button>
      <button
        className={`segmented__item${!wide ? " is-active" : ""}`}
        type="button"
        aria-pressed={!wide}
        onClick={() => onChange(false)}
      >
        {current ? `${t("shell.branch_label")} ${current.name_ar}` : t("home.scope.mine")}
      </button>
    </div>
  );
}
