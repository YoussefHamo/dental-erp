import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { Icon } from "../../../design-system/Icon";
import { t } from "../../../i18n";
import { useMe } from "../../auth/hooks";
import { usePatientSearch } from "../hooks";
import { formatPhone } from "../validation";
import { LoadError } from "../../../design-system/LoadError";

function useDebounced<T>(value: T, ms: number): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const id = window.setTimeout(() => setV(value), ms);
    return () => window.clearTimeout(id);
  }, [value, ms]);
  return v;
}

export function PatientSearchPage() {
  const [params, setParams] = useSearchParams();
  const [text, setText] = useState(params.get("q") ?? "");
  const q = useDebounced(text.trim(), 250);
  const me = useMe().data;
  const canCreate = me?.permissions.includes("patients.write") ?? false;
  const query = usePatientSearch(q);
  const inputRef = useRef<HTMLInputElement>(null);
  useEffect(() => inputRef.current?.focus(), []); // a receptionist types straight away

  useEffect(() => {
    setParams(q ? { q } : {}, { replace: true });
  }, [q, setParams]);

  const rows = query.data?.pages.flatMap((p) => p.results) ?? [];
  const other = query.data?.pages[0]?.other_branches ?? [];

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-head__title">{t("patients.title")}</h1>
          <p className="page-head__sub">{t("patients.sub")}</p>
        </div>
        <div className="spacer" />
        {canCreate && (
          <Link className="btn btn--glass" to="/patients/new">
            <Icon name="plus" /><span>{t("patients.new")}</span>
          </Link>
        )}
      </div>

      <div className="card">
        <div className="card__body">
          <div className="input-group pt-search">
            <Icon name="search" />
            <input
              className="input"
              type="search"
              ref={inputRef}
              value={text}
              onChange={(e) => setText(e.target.value)}
              aria-label={t("patients.search_label")}
              placeholder={t("patients.search_placeholder")}
            />
          </div>
          {other.length > 0 && (
            <p className="pt-hint" role="status">
              <Icon name="info" /> {other.some(Boolean)
                ? t("patients.other_branch").replace("%s", other.filter(Boolean).join(", "))
                : t("patients.other_branch_unnamed")}
            </p>
          )}
        </div>
        {query.isPending && <p className="caption muted pt-pad" role="status">{t("common.loading")}</p>}
        {query.isError && (
          <div className="pt-pad" role="alert">
            <LoadError
              error={query.error}
              message={t("patients.error")}
              onRetry={() => void query.refetch()}
              small
              muted={false}
            />
          </div>
        )}
        {query.isSuccess && rows.length === 0 && (
          <p className="caption muted pt-pad" role="status">
            {q ? t("patients.empty_search") : t("patients.empty_list")}
          </p>
        )}
        {rows.length > 0 && (
          <table className="table">
            <thead>
              <tr>
                <th>{t("patients.col.file")}</th>
                <th>{t("patients.col.name")}</th>
                <th>{t("patients.col.phone")}</th>
                <th>{t("patients.col.age")}</th>
                <th>{t("patients.col.branch")}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((p) => (
                <tr key={p.id}>
                  <td><span className="pt-code ltr">{p.file_number}</span></td>
                  <td><Link to={`/patients/${p.id}`}>{p.full_name}</Link></td>
                  <td className="cell-num">{formatPhone(p.phone)}</td>
                  <td className="cell-num">{p.age ?? "—"}</td>
                  <td>{p.branch.code}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {query.hasNextPage && (
          <div className="pt-pad">
            <button className="btn btn--ghost btn--sm" type="button" disabled={query.isFetchingNextPage} onClick={() => void query.fetchNextPage()}>
              {t("common.more")}
            </button>
          </div>
        )}
      </div>
    </>
  );
}
