import { Icon } from "../../../design-system/Icon";
import { t } from "../../../i18n";

/** A tab of the approved 11 whose module is not built yet. Present, honest, empty. */
export function StubTab({ icon }: { icon: string }) {
  return (
    <div className="tab-stub" role="status">
      <span className="tab-stub__ico"><Icon name={icon} /></span>
      <span className="tab-stub__title">{t("patients.stub.title")}</span>
      <span>{t("patients.stub.body")}</span>
    </div>
  );
}
