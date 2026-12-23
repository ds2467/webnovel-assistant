import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { ModuleHeader } from "./ModuleHeader";

it("test_模块顶栏_账号菜单放在模块标题右侧而不是左侧导航", () => {
  render(
    <ModuleHeader
      title="作品"
      project={null}
      accountMenu={<button type="button">账号入口</button>}
    />,
  );

  const header = screen.getByRole("banner");
  const title = screen.getByText("作品");
  const account = screen.getByRole("button", { name: "账号入口" });

  expect(header).toContainElement(account);
  expect(account.closest(".header-account")).not.toBeNull();
  expect(title.compareDocumentPosition(account) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
});

it("test_模块顶栏_单机模式没有账号菜单时保持原有标题与继续写作入口", () => {
  render(<ModuleHeader title="知识卡" project={{ projectId: "p-1", name: "旧梦" }} onContinue={() => {}} />);

  expect(screen.getByRole("banner")).toHaveTextContent("知识卡");
  expect(screen.getByRole("button", { name: "继续写作 · 旧梦" })).toBeInTheDocument();
  expect(document.querySelector(".header-account")).toBeNull();
});