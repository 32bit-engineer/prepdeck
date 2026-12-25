// Dates are handled in UTC everywhere in the shop.
export const iso = (date) => date.toISOString().slice(0, 10);

export function addDays(date, n) {
  const next = new Date(date);
  next.setUTCDate(next.getUTCDate() + n);
  return next;
}
