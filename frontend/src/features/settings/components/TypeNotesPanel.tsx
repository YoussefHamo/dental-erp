import { useState } from "react";

import { LoadError } from "../../../design-system/LoadError";
import { t } from "../../../i18n";
import { useProcedureTypes, useSetTypeNote } from "../hooks";

/** "بحاجة لأشعة" is a setting per procedure type, not a rule in the chart: the row shows a note
 *  and nothing is blocked (Youssef, 7 Dec). Only pricing.manage may flip it. */
export function TypeNotesPanel({ canManage }: { canManage: boolean }) {
  const types = useProcedureTypes();
  const save = useSetTypeNote();
  const [failed, setFailed] = useState<number | null>(null);

  return (
    <div className="card">
      <div className="card__head">
        <div>
          <div className="card__title">{t("pr.types.title")}</div>
          <div className="card__sub">{t("pr.types.sub")}</div>
        </div>
      </div>
      <div className="card__body">
        {types.isError ? (
          <LoadError error={types.error} message={t("pr.types.error")} onRetry={() => void types.refetch()} />
        ) : (
          <table className="lines">
            <thead>
              <tr>
                <th>{t("pr.types.name")}</th>
                <th>{t("pr.types.code")}</th>
                <th>{t("pr.types.xray")}</th>
              </tr>
            </thead>
            <tbody>
              {(types.data ?? []).map((row) => (
                <tr key={row.id}>
                  <td>
                    <b>{row.name_ar}</b>
                  </td>
                  <td className="num">{row.code}</td>
                  <td>
                    <label className="check">
                      <input
                        type="checkbox"
                        checked={row.xray_note}
                        disabled={!canManage || save.isPending}
                        onChange={(e) =>
                          save.mutate(
                            { id: row.id, xray_note: e.target.checked },
                            { onError: () => setFailed(row.id) },
                          )
                        }
                      />
                      <span>{row.xray_note ? t("pr.types.on") : t("pr.types.off")}</span>
                    </label>
                    {failed === row.id && <div className="caption muted">{t("pr.types.err")}</div>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
