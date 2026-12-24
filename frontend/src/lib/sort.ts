/** Return a new array sorted by `updatedAt` descending (newest first). */
export function sortByUpdated<T extends { updatedAt: string }>(items: T[]): T[] {
  return [...items].sort((left, right) => right.updatedAt.localeCompare(left.updatedAt));
}