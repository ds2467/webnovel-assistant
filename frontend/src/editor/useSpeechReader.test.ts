import { renderHook } from "@testing-library/react";
import { expect, it } from "vitest";
import { splitSpeechChunks, useSpeechReader } from "./useSpeechReader";

it("splitSpeechChunks_按句切分并限制单段长度", () => {
  expect(splitSpeechChunks("")).toEqual([]);
  expect(splitSpeechChunks("第一句。第二句！\n第三句？", 8)).toEqual(["第一句。第二句！", "第三句？"]);
  const long = "甲".repeat(250);
  const chunks = splitSpeechChunks(long, 100);
  expect(chunks).toHaveLength(3);
  expect(chunks.every((item) => item.length <= 100)).toBe(true);
  expect(chunks.join("")).toBe(long);
});

it("useSpeechReader_不支持语音合成时给出降级提示", () => {
  const { result } = renderHook(() => useSpeechReader({ text: "正文。" }));
  if (!result.current.supported) {
    result.current.start();
    expect(result.current.status).toBe("idle");
  } else {
    expect(result.current.rate).toBe(1);
    result.current.setRate(3);
    expect(result.current.rate).toBe(2);
  }
});