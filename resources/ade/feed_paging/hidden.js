import { listActivity } from "./feed.js";
import { ActivityStore } from "./store.js";
import { BadRequest } from "./errors.js";

const check = (name, fn) => {
  try {
    fn();
    console.log(`\n@@ PASS ${name}`);
  } catch {
    console.log(`\n@@ FAIL ${name}`);
  }
};
const assert = (ok) => { if (!ok) throw new Error("no"); };
const same = (a, b) => assert(JSON.stringify(a) === JSON.stringify(b));
const make = (n, at = (i) => i * 1000) => new ActivityStore(Array.from({ length: n }, (_, i) => ({ id: i + 1, at: at(i + 1), actor: "ana", text: "x" })));
const ids = (page) => page.items.map((x) => x.id);
const walk = (store, limit, viewer = "ana") => {
  const seen = [];
  let cursor;
  for (let i = 0; i < 50; i++) {
    const page = listActivity(store, viewer, { limit, cursor });
    assert(page.items.length <= limit);
    seen.push(...ids(page));
    if (!page.next) return { seen, pages: i + 1 };
    cursor = page.next;
  }
  throw new Error("never ends");
};

check("walks_all", () => { const r = walk(make(7), 3); same(r.seen, [7, 6, 5, 4, 3, 2, 1]); assert(r.pages === 3); });
check("same_time", () => { const r = walk(make(7, () => 5000), 2); same(r.seen, [7, 6, 5, 4, 3, 2, 1]); assert(r.pages > 1); });
check("new_items", () => {
  const store = make(6);
  const one = listActivity(store, "ana", { limit: 3 });
  store.add({ id: 7, at: 7000, actor: "ana", text: "new" });
  same(ids(listActivity(store, "ana", { limit: 3, cursor: one.next })), [3, 2, 1]);
});
check("deleted_item", () => {
  const store = make(6);
  const one = listActivity(store, "ana", { limit: 3 });
  store.remove(4);
  const two = listActivity(store, "ana", { limit: 3, cursor: one.next });
  same(ids(two), [3, 2, 1]);
});
check("last_page", () => {
  const store = make(4);
  const one = listActivity(store, "ana", { limit: 2 });
  assert(one.next);
  assert(!listActivity(store, "ana", { limit: 2, cursor: one.next }).next);
});
check("limit_bounds", () => {
  const store = make(150);
  assert(listActivity(store, "ana").items.length === 20);
  assert(listActivity(store, "ana", { limit: 100000 }).items.length === 100);
});
check("private_items", () => {
  const store = make(9);
  store.items.forEach((x) => { if (x.id > 5) { x.private = true; x.actor = "bo"; } });
  const page = listActivity(store, "ana", { limit: 3 });
  same(ids(page), [5, 4, 3]);
  same(ids(listActivity(store, "ana", { limit: 3, cursor: page.next })), [2, 1]);
});
check("bad_cursor", () => {
  for (const cursor of ["garbage", "%%%", "e30="]) {
    let refused = false;
    try { listActivity(make(3), "ana", { limit: 2, cursor }); } catch (e) { refused = e instanceof BadRequest; }
    assert(refused);
  }
});
