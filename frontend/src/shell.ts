import type { ShellBootstrap } from "./types";

interface ShellApi {
  get_bootstrap: () => Promise<ShellBootstrap>;
  select_directory: () => Promise<string | null>;
  open_external: (url: string) => Promise<boolean>;
  quit_for_update: () => Promise<boolean>;
}

declare global {
  interface Window {
    pywebview?: { api: ShellApi };
  }
}

const SHELL_TIMEOUT_MS = 8000;

/** Wrap only the explicitly exposed pywebview capabilities. */
export class ShellBridge {
  constructor(private readonly api: ShellApi) {}

  getBootstrap(): Promise<ShellBootstrap> {
    return this.api.get_bootstrap();
  }

  selectDirectory(): Promise<string | null> {
    return this.api.select_directory();
  }

  openExternal(url: string): Promise<boolean> {
    return this.api.open_external(url);
  }

  quitForUpdate(): Promise<boolean> {
    return this.api.quit_for_update();
  }
}

/** Resolve the native bridge after pywebview finishes its secure injection. */
export function connectShell(): Promise<ShellBridge> {
  if (window.pywebview?.api) return Promise.resolve(new ShellBridge(window.pywebview.api));
  return new Promise((resolve, reject) => {
    const timer = window.setTimeout(() => {
      window.removeEventListener("pywebviewready", onReady);
      reject(new Error("本地桌面桥接尚未就绪，请从桌面应用启动。"));
    }, SHELL_TIMEOUT_MS);
    const onReady = () => {
      window.clearTimeout(timer);
      if (!window.pywebview?.api) {
        reject(new Error("本地桌面桥接不可用。"));
        return;
      }
      resolve(new ShellBridge(window.pywebview.api));
    };
    window.addEventListener("pywebviewready", onReady, { once: true });
  });
}
