import { describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { WorkbenchApi } from "../api/client";
import type { ChapterMetadata } from "../types";
import { SplitReference } from "./SplitReference";

const chapters: ChapterMetadata[] = [
  { id: "c-1", title: "雪落青冥", volume: "第一卷", order: 1, wordCount: 2400,
    status: "定稿", lastAppliedSeq: 0, updatedAt: "" },
  { id: "c-2", title: "钟断三声", volume: "第一卷", order: 2, wordCount: 1500,
    status: "草稿", lastAppliedSeq: 0, updatedAt: "" },
];

function fakeApi(overrides: Record<string, unknown> = {}): WorkbenchApi {
  return {
    getOutline: vi.fn().mockResolvedValue({
      volumes: [{
        title: "卷一 · 出鞘", summary: "少年携剑出山。",
        chapters: [{ title: "第一章 雪落青冥", summary: "初遇与埋伏。" }],
      }],
    }),
    getChapter: vi.fn().mockResolvedValue({
      id: "c-1", title: "雪落青冥", volume: "第一卷", body: "他记得那年的雪。",
      relativePath: "", fileHash: "a".repeat(64), metadata: chapters[0],
    }),
    ...overrides,
  } as unknown as WorkbenchApi;
}

describe("SplitReference", () => {
  it("test_参考槽_默认显示大纲卷章结构", async () => {
    const api = fakeApi();
    render(<SplitReference api={api} projectId="project-1" chapters={chapters}
      excludeChapterId="c-2" onClose={vi.fn()} />);
    const pane = screen.getByRole("complementary", { name: "参考槽" });
    expect(await within(pane).findByText("卷一 · 出鞘")).toBeInTheDocument();
    expect(within(pane).getByText("第一章 雪落青冥")).toBeInTheDocument();
    expect(within(pane).getByText(/初遇与埋伏/)).toBeInTheDocument();
    expect(api.getOutline).toHaveBeenCalledWith("project-1");
  });

  it("test_参考槽_切换另一章只读正文且排除当前章节", async () => {
    const user = userEvent.setup();
    const api = fakeApi();
    render(<SplitReference api={api} projectId="project-1" chapters={chapters}
      excludeChapterId="c-2" onClose={vi.fn()} />);
    const pane = screen.getByRole("complementary", { name: "参考槽" });

    await user.selectOptions(within(pane).getByRole("combobox", { name: "参考内容" }), "chapter");
    // 当前章 c-2 不出现在下拉里。
    const select = within(pane).getByRole("combobox", { name: "参考章节" }) as HTMLSelectElement;
    expect(Array.from(select.options).map((option) => option.value)).toEqual(["c-1"]);
    expect(await within(pane).findByText("他记得那年的雪。")).toBeInTheDocument();
    expect(api.getChapter).toHaveBeenCalledWith("project-1", "c-1");
  });

  it("test_参考槽_读取失败给出提示并可请求关闭", async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    const api = fakeApi({ getOutline: vi.fn().mockRejectedValue(new Error("io")) });
    render(<SplitReference api={api} projectId="project-1" chapters={chapters}
      excludeChapterId="c-2" onClose={onClose} />);
    const pane = screen.getByRole("complementary", { name: "参考槽" });
    expect(await within(pane).findByRole("alert")).toHaveTextContent("大纲读取失败");

    await user.click(within(pane).getByRole("button", { name: "关闭参考槽" }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
