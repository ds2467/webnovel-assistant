// Cross-platform path helpers shared by export and backup dialogs.

const INVALID_FILENAME = /[<>:"/\\|?*\u0000-\u001f]/g;

/** Strip characters that are invalid in a cross-platform file or folder name. */
export function sanitizeFilename(name: string): string {
  return name.replace(INVALID_FILENAME, "").trim() || "untitled";
}

/** Join a directory and a name with a forward slash, dropping trailing separators. */
export function joinPath(directory: string, name: string): string {
  return `${directory.replace(/[\\/]+$/, "")}/${name}`;
}
