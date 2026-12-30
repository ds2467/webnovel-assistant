import { describe, expect, it } from "vitest";
import { countWords } from "./wordCount";

describe("countWords", () => {
  it("counts CJK characters and Latin words like the backend", () => {
    expect(countWords("雨夜里的灯亮了。")).toBe(7);
    expect(countWords("Hello world 你好，don't stop.")).toBe(6);
    expect(countWords("co-op 3.5")).toBe(1);
    expect(countWords("")).toBe(0);
    expect(countWords("，。！？")).toBe(0);
  });
});
