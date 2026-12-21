import { useEffect, useState } from "react";

export type FocusTheme = "paper" | "sepia" | "night";

export interface FocusSettings {
  fontSize: number;
  lineHeight: number;
  theme: FocusTheme;
  typewriter: boolean;
  pomodoroMinutes: number;
}

export const DEFAULT_FOCUS_SETTINGS: FocusSettings = {
  fontSize: 18,
  lineHeight: 2.0,
  theme: "paper",
  typewriter: false,
  pomodoroMinutes: 25,
};

const STORAGE_KEY = "shimo:focus-settings";

const THEMES: readonly { key: FocusTheme; label: string }[] = [
  { key: "paper", label: "纸白" },
  { key: "sepia", label: "羊皮" },
  { key: "night", label: "夜墨" },
];

export function loadFocusSettings(): FocusSettings {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return DEFAULT_FOCUS_SETTINGS;
    const parsed = JSON.parse(raw) as Partial<FocusSettings>;
    const fontSize = Number(parsed.fontSize);
    const lineHeight = Number(parsed.lineHeight);
    const minutes = Number(parsed.pomodoroMinutes);
    const theme: FocusTheme = parsed.theme === "sepia" || parsed.theme === "night"
      ? parsed.theme : "paper";
    return {
      fontSize: Number.isFinite(fontSize) ? Math.min(32, Math.max(14, fontSize)) : DEFAULT_FOCUS_SETTINGS.fontSize,
      lineHeight: Number.isFinite(lineHeight) ? Math.min(2.8, Math.max(1.4, lineHeight)) : DEFAULT_FOCUS_SETTINGS.lineHeight,
      theme,
      typewriter: Boolean(parsed.typewriter),
      pomodoroMinutes: Number.isFinite(minutes)
        ? Math.min(120, Math.max(5, Math.round(minutes)))
        : DEFAULT_FOCUS_SETTINGS.pomodoroMinutes,
    };
  } catch {
    return DEFAULT_FOCUS_SETTINGS;
  }
}

export function saveFocusSettings(settings: FocusSettings): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(settings));
  } catch {
    // Private mode or quota errors must never block writing.
  }
}

interface FocusModeControlsProps {
  settings: FocusSettings;
  onChange: (settings: FocusSettings) => void;
  onExit: () => void;
}

/** Floating focus-mode HUD: typography, theme, typewriter, pomodoro and fullscreen. */
export function FocusModeControls({ settings, onChange, onExit }: FocusModeControlsProps) {
  const [remaining, setRemaining] = useState(settings.pomodoroMinutes * 60);
  const [running, setRunning] = useState(false);
  const [finished, setFinished] = useState(false);
  const [isFullscreen, setIsFullscreen] = useState(Boolean(document.fullscreenElement));

  useEffect(() => {
    setRemaining(settings.pomodoroMinutes * 60);
    setRunning(false);
    setFinished(false);
  }, [settings.pomodoroMinutes]);

  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => {
      setRemaining((value) => Math.max(0, value - 1));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [running]);

  useEffect(() => {
    if (running && remaining === 0) {
      setRunning(false);
      setFinished(true);
    }
  }, [remaining, running]);

  useEffect(() => {
    const onChangeFullscreen = () => setIsFullscreen(Boolean(document.fullscreenElement));
    document.addEventListener("fullscreenchange", onChangeFullscreen);
    return () => document.removeEventListener("fullscreenchange", onChangeFullscreen);
  }, []);

  const update = (patch: Partial<FocusSettings>) => onChange({ ...settings, ...patch });

  const toggleFullscreen = async () => {
    try {
      if (document.fullscreenElement) {
        await document.exitFullscreen?.();
      } else {
        await document.documentElement.requestFullscreen?.();
      }
    } catch {
      // Some desktop shells disallow Fullscreen API; focus mode still applies.
    }
    setIsFullscreen(Boolean(document.fullscreenElement));
  };

  const minutes = String(Math.floor(remaining / 60)).padStart(2, "0");
  const seconds = String(remaining % 60).padStart(2, "0");

  return (
    <div className="focus-hud" role="region" aria-label="专注写作设置">
      <div className="focus-hud-row">
        <span className="focus-timer" role="timer" aria-label="番茄钟">{minutes}:{seconds}</span>
        <button type="button" className="focus-hud-button is-primary" onClick={() => {
          if (remaining === 0) setRemaining(settings.pomodoroMinutes * 60);
          setFinished(false);
          setRunning((value) => !value);
        }}>{running ? "暂停" : "开始专注"}</button>
        <button type="button" className="focus-hud-button" onClick={() => {
          setRunning(false);
          setFinished(false);
          setRemaining(settings.pomodoroMinutes * 60);
        }}>重置</button>
        <select className="focus-hud-select" aria-label="番茄时长" value={settings.pomodoroMinutes}
          onChange={(event) => update({ pomodoroMinutes: Number(event.target.value) })}>
          {[15, 25, 45].map((value) => <option key={value} value={value}>{value} 分钟</option>)}
        </select>
        {finished && <span className="focus-timer-done" role="status">本轮专注完成</span>}
      </div>
      <div className="focus-hud-row">
        <div className="focus-stepper" role="group" aria-label="字号">
          <button type="button" aria-label="减小字号" disabled={settings.fontSize <= 14}
            onClick={() => update({ fontSize: settings.fontSize - 1 })}>A−</button>
          <span>{settings.fontSize}px</span>
          <button type="button" aria-label="增大字号" disabled={settings.fontSize >= 32}
            onClick={() => update({ fontSize: settings.fontSize + 1 })}>A+</button>
        </div>
        <div className="focus-stepper" role="group" aria-label="行距">
          <button type="button" aria-label="减小行距" disabled={settings.lineHeight <= 1.4}
            onClick={() => update({ lineHeight: Number((settings.lineHeight - 0.1).toFixed(1)) })}>行−</button>
          <span>{settings.lineHeight.toFixed(1)}</span>
          <button type="button" aria-label="增大行距" disabled={settings.lineHeight >= 2.8}
            onClick={() => update({ lineHeight: Number((settings.lineHeight + 0.1).toFixed(1)) })}>行+</button>
        </div>
        <button type="button" className="focus-hud-button" aria-pressed={settings.typewriter}
          title="让光标所在行保持屏幕中部" onClick={() => update({ typewriter: !settings.typewriter })}>
          打字机
        </button>
      </div>
      <div className="focus-hud-row">
        <div className="focus-theme-switch" role="group" aria-label="背景主题">
          {THEMES.map((theme) => (
            <button key={theme.key} type="button" aria-pressed={settings.theme === theme.key}
              className={`focus-theme-${theme.key}`}
              onClick={() => update({ theme: theme.key })}>{theme.label}</button>
          ))}
        </div>
        <button type="button" className="focus-hud-button" onClick={() => void toggleFullscreen()}>
          {isFullscreen ? "退出全屏" : "全屏"}
        </button>
        <button type="button" className="focus-hud-button is-exit" onClick={onExit}>退出专注</button>
      </div>
    </div>
  );
}

export function focusThemeColors(theme: FocusTheme): { background: string; color: string } {
  if (theme === "sepia") return { background: "#f4ead8", color: "#3d3326" };
  if (theme === "night") return { background: "#1f2328", color: "#ddd6c8" };
  return { background: "#fffdf8", color: "#26231f" };
}