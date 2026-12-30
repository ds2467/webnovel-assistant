/**
 * Word counting shared by the live editor HUD and save-time state, mirroring the
 * backend rule: CJK characters + Latin words (hyphen/apostrophe joined).
 */
export const CHINESE_CHAR = /[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]/g;
export const ENGLISH_WORD = /[A-Za-z]+(?:['-][A-Za-z]+)*/g;

export function countWords(value: string): number {
  if (!value) return 0;
  return (value.match(CHINESE_CHAR)?.length ?? 0) + (value.match(ENGLISH_WORD)?.length ?? 0);
}
