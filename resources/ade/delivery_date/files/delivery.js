// product: { name, stock, packDays }. packDays: workdays before it can go on the van, 0 for most things.
// service: "standard" or "express". now: a Date.
// Returns the day it arrives as "2025-03-06", or null when we cannot promise one.
export function deliveryDate(product, service, now, island = false) {
  // TODO
  throw new Error("Delivery dates are not built yet");
}
