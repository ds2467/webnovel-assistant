export const OPEN_UPDATE_EVENT = "shimo-open-update";

/** Ask the always-mounted update gate to open and re-check for updates. */
export function requestUpdateCheck(): void {
  window.dispatchEvent(new Event(OPEN_UPDATE_EVENT));
}