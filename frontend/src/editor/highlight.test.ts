import { describe, expect, it } from "vitest";
import type { SettingEntry } from "../types";
import {
  collectInlineTerms, findInlineMatches, matchAtOffset, paragraphIndexAt, paragraphSpans, splitSourceLines,
} from "./highlight";

const entries: SettingEntry[] = [
  { id: "s-1", type: "character", name: "沈砚", aliases: ["阿砚"], fields: {}, refs: [], body: "" },
  { id: "s-2", type: "character", name: "沈砚书", aliases: ["阿砚"], fields: {}, refs: [], body: "" },
  { id: "s-3", type: "worldview", name: "雾都", aliases: [], fields: {}, refs: [], body: "" },
];

describe("inline highlight terms", () => {
  it("collects names and aliases longest-first and dedupes repeated aliases", () => {
    const terms = collectInlineTerms(entries);
    expect(terms.map((term) => term.text)).toEqual(["沈砚书", "沈砚", "阿砚", "雾都"]);
    expect(terms.find((term) => term.text === "阿砚")?.key).toBe("s-1:阿砚");
    expect(terms.find((term) => term.text === "雾都")?.kind).toBe("glossary");
    expect(terms.find((term) => term.text === "沈砚")?.kind).toBe("character");
    expect(collectInlineTerms([])).toEqual([]);
    expect(collectInlineTerms([{ ...entries[0], name: "  " }])).toEqual([]);
  });

  it("matches longest term first without overlaps and respects the cap", () => {
    const body = "沈砚书走进雾都，阿砚跟在后面。";
    const matches = findInlineMatches(body, collectInlineTerms(entries));
    expect(matches.map((match) => [match.start, match.end, match.term.text])).toEqual([
      [0, 3, "沈砚书"],
      [5, 7, "雾都"],
      [8, 10, "阿砚"],
    ]);
    expect(findInlineMatches(body, collectInlineTerms(entries), 1)).toHaveLength(1);
    expect(findInlineMatches("", collectInlineTerms(entries))).toEqual([]);
    expect(findInlineMatches(body, [])).toEqual([]);
  });

  it("finds the match under a caret offset", () => {
    const matches = findInlineMatches("沈砚书走进雾都。", collectInlineTerms(entries));
    expect(matchAtOffset(matches, 1)?.term.text).toBe("沈砚书");
    expect(matchAtOffset(matches, 3)).toBeNull();
    expect(matchAtOffset(matches, 5)?.term.text).toBe("雾都");
    expect(matchAtOffset(matches, 0)?.term.text).toBe("沈砚书");
  });
});

describe("paragraph spans", () => {
  const body = "第一段\n\n第二段\n第三段";

  it("treats each non-empty line as one paragraph", () => {
    expect(paragraphSpans(body)).toEqual([
      { start: 0, end: 3 },
      { start: 5, end: 8 },
      { start: 9, end: 12 },
    ]);
    expect(paragraphSpans("")).toEqual([]);
    expect(paragraphSpans("\n\n")).toEqual([]);
  });

  it("maps caret offsets to the active paragraph", () => {
    expect(paragraphIndexAt(body, 0)).toBe(0);
    expect(paragraphIndexAt(body, 3)).toBe(0);
    expect(paragraphIndexAt(body, 4)).toBe(0);
    expect(paragraphIndexAt(body, 6)).toBe(1);
    expect(paragraphIndexAt(body, 8)).toBe(1);
    expect(paragraphIndexAt(body, 10)).toBe(2);
    expect(paragraphIndexAt(body, 999)).toBe(2);
    expect(paragraphIndexAt("", 0)).toBe(-1);
    expect(paragraphIndexAt("\n\n第一段", 1)).toBe(-1);
  });

  it("splits lines while keeping absolute offsets", () => {
    expect(splitSourceLines("a\nbc")).toEqual([{ text: "a", start: 0 }, { text: "bc", start: 2 }]);
    expect(splitSourceLines("a\n")).toEqual([{ text: "a", start: 0 }, { text: "", start: 2 }]);
    expect(splitSourceLines("")).toEqual([{ text: "", start: 0 }]);
  });
});
