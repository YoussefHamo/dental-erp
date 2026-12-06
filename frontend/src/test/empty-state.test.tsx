/** The rule Youssef set on 6 Dec: a load that failed says so, and never leaves an empty state
 *  behind it claiming the list is empty. */
import { render, screen } from "@testing-library/react";

import { ar } from "../i18n/ar";
import { EmptyState } from "../design-system/EmptyState";
import { LoadError } from "../design-system/LoadError";
import { expectErrorBesideAction } from "./error-visibility";

it("tells the person the load failed, offers a retry, and keeps the empty state away", () => {
  render(
    <>
      <LoadError error={new Error("x")} message={ar["refund.load_error"]} onRetry={() => {}} small />
      <EmptyState failed>
        <p>{ar["refund.empty"]}</p>
      </EmptyState>
    </>,
  );
  const alert = screen.getByRole("alert");
  expect(alert).toHaveTextContent(ar["refund.load_error"]);
  expectErrorBesideAction(alert);
  expect(screen.getByRole("button", { name: ar["common.retry"] })).toBeInTheDocument();
  expect(screen.queryByText(ar["refund.empty"])).toBeNull();
});

it("shows nothing at all when the load worked, and the empty state then speaks", () => {
  render(
    <EmptyState failed={false}>
      <p>{ar["refund.empty"]}</p>
    </EmptyState>,
  );
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.getByText(ar["refund.empty"])).toBeInTheDocument();
});
