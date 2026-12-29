import { expect, it } from "vitest";
import styles from "./styles.css?raw";

it("test_知识卡编辑窗最小化_不被固定宽高规则覆盖", () => {
  expect(styles).toContain(
    ".modal-panel.knowledge-editor-panel:not(.is-maximized):not(.is-minimized)",
  );
  // 旧的单 :not(.is-maximized) 优先级高于 .modal-panel.is-minimized，最小化后仍占满 960x760。
  expect(styles).not.toMatch(
    /\.modal-panel\.knowledge-editor-panel:not\(\.is-maximized\)\s*\{/,
  );
});

it("test_知识卡编辑窗操作栏_上边距覆盖通用弹窗操作栏", () => {
  expect(styles).toMatch(
    /\.modal-actions\.knowledge-editor-actions\s*\{\s*@apply mt-0\b/,
  );
});
