import { badge, lines } from "./bell.js";

const check = (name, fn) => {
  try {
    fn();
    console.log(`\n@@ PASS ${name}`);
  } catch {
    console.log(`\n@@ FAIL ${name}`);
  }
};
const assert = (ok) => { if (!ok) throw new Error("no"); };
const like = (who, at, more = {}) => ({ id: at, kind: "like", userName: who, photoTitle: "Sunset", at, wasSeen: false, ...more });
const texts = (events) => lines(events, "Me").map((l) => l.text);

check("one_line", () => { assert(texts([like("Ann", 1), like("Bo", 2)]).length === 1); assert(texts([like("Ann", 1)])[0] === 'Ann liked "Sunset"'); });
check("kept_apart", () => { const all = [like("Ann", 1), like("Bo", 2), like("Cy", 3, { photoTitle: "Boat" }), like("Di", 4, { kind: "comment" })]; assert(texts(all).length === 3); });
check("names", () => { assert(texts([like("Ann", 1), like("Cy", 3), like("Bo", 2)])[0] === 'Cy, Bo and 1 other liked "Sunset"'); });
check("same_person", () => { assert(texts([like("Ann", 1), like("Bo", 2), like("Ann", 3)])[0] === 'Ann and Bo liked "Sunset"'); });
check("follows", () => { const follow = (who, at) => like(who, at, { kind: "follow", photoTitle: null }); assert(JSON.stringify(texts([follow("Ann", 1), follow("Bo", 2)])) === '["Bo and Ann followed you"]'); });
check("own", () => { assert(JSON.stringify(texts([like("Me", 5), like("Ann", 1)])) === JSON.stringify(['Ann liked "Sunset"']) && badge([like("Me", 5)], "Me") === 0); });
check("newest_first", () => {
  const all = lines([like("Ann", 1), like("Cy", 5, { photoTitle: "Boat" }), like("Bo", 9)], "Me");
  assert(all.map((l) => l.at).join() === "9,5" && all[0].text.includes("Sunset"));
  assert(lines([like("Ann", 1), like("Cy", 5, { photoTitle: "Boat" })], "Me")[0].text.includes("Boat"));
});
check("unread", () => {
  const all = lines([like("Ann", 1, { wasSeen: true }), like("Bo", 2), like("Cy", 3, { photoTitle: "Boat", wasSeen: true })], "Me");
  assert(all.length === 2 && all.find((l) => l.text.includes("Sunset")).unread === true && all.find((l) => l.text.includes("Boat")).unread === false);
});
check("badge", () => { assert(badge([like("Ann", 1), like("Bo", 2), like("Cy", 3, { photoTitle: "Boat" }), like("Di", 4, { photoTitle: "Old", wasSeen: true })], "Me") === 2); });
check("list_untouched", () => { const all = [like("Ann", 1), like("Cy", 3), like("Bo", 2)], before = JSON.stringify(all); assert(lines(all, "Me").length === 1); assert(JSON.stringify(all) === before); });
