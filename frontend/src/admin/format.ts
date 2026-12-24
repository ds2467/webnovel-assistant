/** Shared formatting helpers for the central admin console. */

export function formatTime(value: string | null | undefined): string {
  if (!value) return "—";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleString("zh-CN", { hour12: false });
}

export function formatNumber(value: number): string {
  return new Intl.NumberFormat("zh-CN").format(value || 0);
}