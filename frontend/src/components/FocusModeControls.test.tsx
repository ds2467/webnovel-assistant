import { act, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { DEFAULT_FOCUS_SETTINGS, FocusModeControls } from "./FocusModeControls";

it("test_专注工具条_字号行距主题与打字机可调", async () => {
  const onChange = vi.fn();
  render(<FocusModeControls settings={{ ...DEFAULT_FOCUS_SETTINGS, fontSize: 18, lineHeight: 2 }}
    onChange={onChange} onExit={vi.fn()} />);

  await userEvent.click(screen.getByRole("button", { name: "增大字号" }));
  expect(onChange).toHaveBeenLastCalledWith(expect.objectContaining({ fontSize: 19 }));
  await userEvent.click(screen.getByRole("button", { name: "减小行距" }));
  expect(onChange).toHaveBeenLastCalledWith(expect.objectContaining({ lineHeight: 1.9 }));
  await userEvent.click(screen.getByRole("button", { name: "羊皮" }));
  expect(onChange).toHaveBeenLastCalledWith(expect.objectContaining({ theme: "sepia" }));
  await userEvent.click(screen.getByRole("button", { name: "打字机" }));
  expect(onChange).toHaveBeenLastCalledWith(expect.objectContaining({ typewriter: true }));
});

it("test_专注工具条_番茄钟开始暂停重置与退出", async () => {
  vi.useFakeTimers();
  try {
    const onExit = vi.fn();
    render(<FocusModeControls settings={DEFAULT_FOCUS_SETTINGS} onChange={vi.fn()} onExit={onExit} />);
    expect(screen.getByRole("timer", { name: "番茄钟" })).toHaveTextContent("25:00");
    fireEvent.click(screen.getByRole("button", { name: "开始专注" }));
    act(() => { vi.advanceTimersByTime(2000); });
    expect(screen.getByRole("timer", { name: "番茄钟" })).toHaveTextContent("24:58");
    fireEvent.click(screen.getByRole("button", { name: "暂停" }));
    expect(screen.getByRole("button", { name: "开始专注" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "重置" }));
    expect(screen.getByRole("timer", { name: "番茄钟" })).toHaveTextContent("25:00");
    fireEvent.click(screen.getByRole("button", { name: "退出专注" }));
    expect(onExit).toHaveBeenCalledTimes(1);
  } finally {
    vi.useRealTimers();
  }
});