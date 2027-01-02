/**
 * Get up to two initials from a name, shown in place of a missing profile photo.
 */
export const getInitials = (name: string): string =>
  name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map(word => Array.from(word)[0].toUpperCase())
    .join("");
