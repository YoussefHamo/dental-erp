import { t } from "../i18n";

export function HomePage() {
  return (
    <>
      <div className="page-head">
        <div className="grow">
          <h1 className="page-head__title">{t("home.title")}</h1>
          <div className="page-head__sub">{t("home.sub")}</div>
        </div>
      </div>
      <div className="card home-empty">
        <p className="muted">{t("home.placeholder")}</p>
      </div>
    </>
  );
}
