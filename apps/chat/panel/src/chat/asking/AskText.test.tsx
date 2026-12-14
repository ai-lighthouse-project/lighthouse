// AskText.tsx: what an agent lined up for a terminal drawn as that -- a table, or as typed -- and the rest as markdown.
import { cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { AskText, shaped } from "./AskText";

afterEach(cleanup);

const RANKED = "# | Country       | Population\n1 | India         | 1.45 B\n2 | China         | 1.41 B";

describe("the words of what an agent asks", () => {
  it("draws rows split by bars alike as a table, a # column no heading", () => {
    expect(shaped(RANKED)).toEqual({
      kind: "table",
      rows: [
        ["#", "Country", "Population"],
        ["1", "India", "1.45 B"],
        ["2", "China", "1.41 B"],
      ],
    });
    const { container } = render(<AskText text={RANKED} />);
    expect([...container.querySelectorAll("th")].map((c) => c.textContent)).toEqual(["#", "Country", "Population"]);
    expect(container.querySelectorAll("tbody tr").length).toBe(2);
    expect(container.querySelector("h1")).toBeNull();
  });

  it("keeps what is spaced to line up as typed", () => {
    const text = "name      size\nalpha     12 KB\nbravo      3 MB";
    expect(shaped(text).kind).toBe("pre");
    expect(render(<AskText text={text} />).container.querySelector("pre.ask-pre")!.textContent).toBe(text);
    expect(shaped("┌──┐\n│ok│\n└──┘").kind).toBe("pre");
  });

  it("reads the rest as markdown: a sentence, a list, a markdown table", () => {
    expect(shaped("Select 'Male'").kind).toBe("markdown");
    expect(shaped("One row of tabs:\n- General\n- Models").kind).toBe("markdown");
    expect(shaped("| a | b |\n|---|---|\n| 1 | 2 |").kind).toBe("markdown");
    expect(shaped("Use `a | b` to pipe").kind).toBe("markdown");
    expect(shaped("a | b\nno bars here").kind).toBe("markdown");
  });
});
