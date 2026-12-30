import { afterEach, describe, expect, it } from "vitest";
import { computeTypewriterScrollTop, measureCaretTop, resetTypewriterMirror } from "./typewriter";

afterEach(() => resetTypewriterMirror());

describe("typewriter scrolling", () => {
  it("centers the caret line with clamping and a configurable ratio", () => {
    expect(computeTypewriterScrollTop(1000, 400, 3000, 0.42)).toBe(832);
    expect(computeTypewriterScrollTop(50, 400, 3000)).toBe(0);
    expect(computeTypewriterScrollTop(2900, 400, 3000)).toBe(2600);
    expect(computeTypewriterScrollTop(1000, 0, 3000)).toBe(0);
    // Out-of-range ratios are clamped to a usable band.
    expect(computeTypewriterScrollTop(1000, 400, 3000, 5)).toBe(640);
    expect(computeTypewriterScrollTop(1000, 400, 3000, -1)).toBe(960);
  });

  it("returns null when layout is unavailable (jsdom has zero clientWidth)", () => {
    const textarea = document.createElement("textarea");
    textarea.value = "第一行\n第二行";
    expect(measureCaretTop(textarea, 3)).toBeNull();
  });
});
