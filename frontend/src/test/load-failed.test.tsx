/** The shared failure surface: a load that failed says so, and never leaves an empty state behind
 *  it pretending the list is empty (Youssef, 6 Dec). */
import { render, screen } from "@testing-library/react";

import { ar } from "../i18n/ar";
import { EmptyState, LoadFailed } from "../features/shell/components/LoadFailed";
import { expectErrorBesideAction } from "./error-visibility";

it("tells the person the load failed, offers a retry, and keeps the empty state away", () => {
  render(
    <>
      <LoadFailed failed onRetry={() => {}} message={ar["refund.load_error"]} />
      <EmptyState failed>
        <p>{ar["refund.empty"]}</p>
      </EmptyState>
    </>,
  );
  const alert = screen.getByRole("alert");
  expect(alert).toHaveTextContent(ar["refund.load_error"]);
  // The shared helper every error surface is checked with: on a page it may not sit inside a box
  // that scrolls, and in a dialog it must sit in the foot beside the buttons.
  expectErrorBesideAction(alert);
  expect(screen.getByRole("button", { name: ar["common.retry"] })).toBeInTheDocument();
  expect(screen.queryByText(ar["refund.empty"])).toBeNull();
});

it("shows nothing at all when the load worked, and the empty state then speaks", () => {
  render(
    <>
      <LoadFailed failed={false} />
      <EmptyState failed={false}>
        <p>{ar["refund.empty"]}</p>
      </EmptyState>
    </>,
  );
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.getByText(ar["refund.empty"])).toBeInTheDocument();
});
