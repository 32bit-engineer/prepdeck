import { deliveryDate } from "./delivery.js";

const check = (name, fn) => {
  try {
    fn();
    console.log(`\n@@ PASS ${name}`);
  } catch {
    console.log(`\n@@ FAIL ${name}`);
  }
};
const assert = (ok) => { if (!ok) throw new Error("no"); };
const LAMP = { name: "Lamp", stock: 4, packDays: 0 };
const on = (at, service = "express", product = LAMP, island = false) => deliveryDate(product, service, new Date(at), island);

check("morning", () => { assert(on("2025-03-03T10:00:00Z", "standard") === "2025-03-06" && on("2025-03-03T12:59:00Z") === "2025-03-04"); });
check("van_gone", () => { assert(on("2025-03-03T13:00:00Z") === "2025-03-05" && on("2025-03-03T22:00:00Z", "standard") === "2025-03-07"); });
check("over_weekend", () => { assert(on("2025-03-06T10:00:00Z", "standard") === "2025-03-11" && on("2025-03-07T10:00:00Z") === "2025-03-10"); });
check("friday_late", () => { assert(on("2025-03-07T14:00:00Z") === "2025-03-11"); });
check("weekend_order", () => { assert(on("2025-03-08T09:00:00Z") === "2025-03-11" && on("2025-03-08T15:00:00Z") === "2025-03-11" && on("2025-03-09T23:00:00Z") === "2025-03-11"); });
check("holiday", () => { assert(on("2025-04-17T10:00:00Z") === "2025-04-22" && on("2025-04-18T10:00:00Z") === "2025-04-23"); });
check("packing", () => { assert(on("2025-03-03T10:00:00Z", "express", { ...LAMP, packDays: 2 }) === "2025-03-06" && on("2025-03-06T10:00:00Z", "express", { ...LAMP, packDays: 2 }) === "2025-03-11"); });
check("island", () => { assert(on("2025-03-03T10:00:00Z", "express", LAMP, true) === "2025-03-06" && on("2025-03-03T10:00:00Z", "standard", LAMP, true) === "2025-03-10"); });
check("no_stock", () => { assert(on("2025-03-03T10:00:00Z", "express", { ...LAMP, stock: 0 }) === null); });
check("no_service", () => { assert(on("2025-03-03T10:00:00Z", "drone") === null); });
