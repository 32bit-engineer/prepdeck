// Press Run to check your work. These checks are a start, not the whole story: add your own.
import { listActivity } from "./feed.js";
import { ActivityStore } from "./store.js";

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
  if (JSON.stringify(got) !== JSON.stringify(want)) throw new Error(`got ${JSON.stringify(got)}, expected ${JSON.stringify(want)}`);
};
const ids = (page) => page.items.map((item) => item.id);
const five = () => new ActivityStore([1, 2, 3, 4, 5].map((id) => ({ id, at: id * 1000, actor: "ana", text: `did ${id}` })));

check("the newest item comes first", () => equal(ids(listActivity(five(), "ana")), [5, 4, 3, 2, 1]));
check("a page has the size that was asked for", () => equal(ids(listActivity(five(), "ana", { limit: 2 })), [5, 4]));
check("next leads to the following page", () => {
  const store = five();
  const first = listActivity(store, "ana", { limit: 2 });
  equal(ids(listActivity(store, "ana", { limit: 2, cursor: first.next })), [3, 2]);
});
console.log(`${results.filter(Boolean).length}/${results.length} tests passed`);
