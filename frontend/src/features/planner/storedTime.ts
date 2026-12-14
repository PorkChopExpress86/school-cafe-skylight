// A stored time ends in its UTC offset ("-05:00", "+00:00" or "Z"); legacy rows have no offset.
const HAS_OFFSET = /(Z|[+-]\d{2}:?\d{2})$/i

/**
 * Format a time the planner stored. A time with an offset is an exact instant, shown in Central Time
 * whatever zone the browser is in. A legacy naive time is the wall-clock time it was recorded as, so it
 * is shown as it reads. A value that is not a time is returned unchanged.
 */
export function formatStoredTime(value: string, options: Intl.DateTimeFormatOptions): string {
  const d = new Date(value)
  if (isNaN(d.getTime())) return value
  return d.toLocaleString("en-US", { ...options, ...(HAS_OFFSET.test(value) ? { timeZone: "America/Chicago" } : {}) })
}
