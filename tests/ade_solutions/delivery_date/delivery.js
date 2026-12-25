import { DAYS, ISLAND_EXTRA } from "./carrier.js";
import { addDays, iso } from "./dates.js";
import { HOLIDAYS, VAN_LEAVES } from "./settings.js";

const isWorkday = (date) => ![0, 6].includes(date.getUTCDay()) && !HOLIDAYS.includes(iso(date));

function addWorkdays(date, n) {
  while (n > 0) {
    date = addDays(date, 1);
    if (isWorkday(date)) n--;
  }
  return date;
}

export function deliveryDate(product, service, now, island = false) {
  if (product.stock < 1 || !(service in DAYS)) return null;
  const wait = isWorkday(now) && now.getUTCHours() < VAN_LEAVES ? 0 : 1;
  const road = DAYS[service] + (island ? ISLAND_EXTRA : 0);
  return iso(addWorkdays(now, wait + product.packDays + road));
}
