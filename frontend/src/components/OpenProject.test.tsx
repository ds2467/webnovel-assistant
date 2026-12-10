import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { ShellBridge } from "../shell";
import { OpenProject } from "./OpenProject";

describe("OpenProject", () => {
  it("test_选择目录并提交_传递真实书库路径和作品名", async () => {
    const shell = { selectDirectory: vi.fn().mockResolvedValue("C:/Writing/Novel") } as unknown as ShellBridge;
    const onOpen = vi.fn().mockResolvedValue(undefined);
    render(<OpenProject shell={shell} busy={false} error="" onOpen={onOpen} />);
    expect(screen.getByRole("button", { name: /进入工作台/ })).toBeDisabled();

    await userEvent.click(screen.getByRole("button", { name: /选择本地文件夹/ }));
    await userEvent.clear(screen.getByLabelText("作品名称"));
    await userEvent.type(screen.getByLabelText("作品名称"), "雾都余烬");
    await userEvent.click(screen.getByRole("button", { name: /进入工作台/ }));

    expect(onOpen).toHaveBeenCalledWith("C:/Writing/Novel", "雾都余烬");
  });
});
