import type { ReactNode } from "react";
import type { Project } from "../types";
import { Icon } from "./Icon";

interface ModuleHeaderProps {
  title: string;
  /** 当前已打开的作品；没有时提示尚未打开。 */
  project: Project | null;
  /** 存在当前作品时，右侧提供一键回到写作台。 */
  onContinue?: () => void;
  /** 账号菜单槽位：放在顶栏右侧操作区，与写作台顶栏位置一致。 */
  accountMenu?: ReactNode;
}

/**
 * 模块页共用顶栏：与写作台同一套三段结构——左（品牌 + 作品/模块面包屑）、
 * 中（留白，与写作台的轻量保存态同位）、右（返回写作台 + 账号菜单）。
 */
export function ModuleHeader({ title, project, onContinue, accountMenu }: ModuleHeaderProps) {
  return (
    <header className="app-header module-header">
      <div className="header-left">
        <span className="header-brand"><Icon name="book" /></span>
        <span className="header-brand-name">拾墨</span>
        <span className="header-divider" />
        {project
          ? <span className="header-crumb"><span className="header-crumb-root">{project.name}</span>
            <span className="header-crumb-sep" aria-hidden="true">/</span>
            <span className="header-crumb-current">{title}</span></span>
          : <span className="header-crumb"><span className="header-crumb-current">{title}</span></span>}
      </div>
      <div className="header-center" />
      <div className="header-right">
        {project && onContinue && (
          <button type="button" className="header-act header-act-primary" onClick={onContinue}>
            返回写作台 · {project.name}
          </button>
        )}
        {project && !onContinue && (
          <span className="header-note">当前作品：{project.name}</span>
        )}
        {!project && <span className="header-note">尚未打开作品</span>}
        {accountMenu && <div className="header-account">{accountMenu}</div>}
      </div>
    </header>
  );
}
