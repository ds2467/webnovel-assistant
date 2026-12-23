import type { ReactNode } from "react";
import type { Project } from "../types";
import { Icon } from "./Icon";

interface ModuleHeaderProps {
  title: string;
  /** 当前已打开的作品；没有时提示尚未打开。 */
  project: Project | null;
  /** 存在当前作品时，右侧提供一键回到写作台。 */
  onContinue?: () => void;
  /** 账号菜单槽位：放在模块标题右侧，避免放进左侧窄导航里被挤压裁切。 */
  accountMenu?: ReactNode;
}

/** 模块页共用顶栏：与写作台同一套品牌与顶栏样式，保持一致。 */
export function ModuleHeader({ title, project, onContinue, accountMenu }: ModuleHeaderProps) {
  return (
    <header className="app-header">
      <div className="flex min-w-0 items-center gap-3">
        <span className="header-brand"><Icon name="book" /></span>
        <span className="text-sm font-semibold tracking-[0.16em]">拾墨</span>
        <span className="header-divider" />
        <span className="truncate text-xs text-muted">{title}</span>
        {accountMenu && <div className="header-account">{accountMenu}</div>}
      </div>
      <div className="header-acts" />
      <div className="flex shrink-0 items-center gap-2">
        {project && onContinue ? (
          <button type="button" className="header-act header-act-primary" onClick={onContinue}>
            继续写作 · {project.name}
          </button>
        ) : (
          <span className="mr-1 hidden text-[11px] tracking-wide text-muted sm:inline">
            {project ? `当前作品：${project.name}` : "尚未打开作品"}
          </span>
        )}
      </div>
    </header>
  );
}
