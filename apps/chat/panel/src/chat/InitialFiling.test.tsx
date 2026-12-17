import { act } from "@testing-library/react";
import { afterEach, beforeAll, expect, it } from "vitest";
import { loadVendored } from "@lighthouse/ui/testing";
import { ACTOR, testPage, turn } from "./testing";
import { useChatData } from "./data";

beforeAll(() => loadVendored());
afterEach(() => document.body.replaceChildren());

it("shows folder placement only in the matching pane and clears it on confirmation", () => {
  const first = testPage([turn(0)]).page;
  const second = testPage([turn(0)]).page;
  const pending = "Folder placement pending";
  const declined = "Couldn’t confirm folder placement";

  const record = (filing?: "pending" | "declined") =>
    act(() => useChatData.getState().list(first.feed.key, { ...ACTOR, initial_filing: filing }));

  first.draw();
  record("pending");
  expect(first.frame?.textContent).toContain(pending);

  second.draw();
  expect(second.frame?.textContent).not.toContain(pending);
  first.draw();
  expect(first.frame?.textContent).toContain(pending);

  record("declined");
  expect(first.frame?.textContent).not.toContain(pending);
  expect(first.frame?.textContent).toContain(declined);

  record();
  expect(first.frame?.textContent).not.toContain(pending);
  expect(first.frame?.textContent).not.toContain(declined);
});
