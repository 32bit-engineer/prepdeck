// Press Run to check your work. These checks are a start, not the whole story: add your own.
import { deliveryDate } from "./delivery.js";
import { addDays, iso } from "./dates.js";

const results = [];
const check = (name, fn) => {
  try {
    fn();
    results.push(true);
    console.log(`PASS  ${name}`);
  } catch (e) {
    results.push(false);
    console.log(`FAIL  ${name}: ${e.message}`);
  }
};
const equal = (got, want) => {
  if (got !== want) throw new Error(`got ${got}, expected ${want}`);
};
const LAMP = { name: "Lamp", stock: 4, packDays: 0 };

check("days can be added", () => equal(iso(addDays(new Date("2025-02-28T10:00:00Z"), 1)), "2025-03-01"));
check("ordered on Monday morning, there on Thursday", () => equal(deliveryDate(LAMP, "standard", new Date("2025-03-03T10:00:00Z")), "2025-03-06"));
check("express is there the next day", () => equal(deliveryDate(LAMP, "express", new Date("2025-03-03T10:00:00Z")), "2025-03-04"));
console.log(`${results.filter(Boolean).length}/${results.length} tests passed`);
